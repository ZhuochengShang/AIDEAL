#!/usr/bin/env python3
"""Run native SQL alias equivalence controls in one isolated SedonaDB runtime."""
from __future__ import annotations

import hashlib
import json
import re
import sys

from sedona_runtime import initialize_sedona


def stable(value) -> str:
    return hashlib.sha256(repr(value).encode()).hexdigest()


def query(connection, sql: str) -> dict:
    try:
        table = connection.sql(sql).to_arrow_table()
    except BaseException as error:
        return {"ok": False,
                "type": type(error).__module__ + "." + type(error).__qualname__,
                "message": str(error)}
    return {"ok": True, "rows_sha256": stable(table.to_pylist()),
            "schema": str(table.schema), "row_count": table.num_rows}


def normalized_error(value: dict, names: tuple[str, str]) -> tuple[str, str]:
    message = value["message"]
    for name in names:
        message = re.sub(re.escape(name), "<function>", message,
                         flags=re.IGNORECASE)
    return value["type"], message


def main() -> int:
    request = json.load(sys.stdin)
    if (request.get("schema") != "aideal.sedonadb_alias_control_request.v1"
            or request.get("mode") not in {"baseline", "treatment"}
            or not isinstance(request.get("cases"), list)
            or not request["cases"]):
        raise ValueError("Invalid SQL alias control request")
    connection = initialize_sedona().connect()
    registered = {name.casefold() for name in
                  connection._impl.list_scalar_udfs() +
                  connection._impl.list_aggregate_udfs()}
    cases = []
    for case in request["cases"]:
        required = {"target_function", "alias", "valid_sql_template",
                    "error_sql_template", "unrelated_sql"}
        if set(case) != required:
            raise ValueError("Invalid SQL alias control case")
        target, alias = case["target_function"], case["alias"]
        if not target.startswith("sql:") or "{function}" not in case["valid_sql_template"] \
                or "{function}" not in case["error_sql_template"]:
            raise ValueError("Alias control must use an exact SQL function template")
        canonical = target.removeprefix("sql:")
        if canonical.casefold() not in registered:
            raise ValueError("Canonical SQL function is absent from the runtime")
        unrelated = query(connection, case["unrelated_sql"])
        if not unrelated["ok"]:
            raise ValueError("Independent unrelated SQL control did not pass")
        if request["mode"] == "baseline":
            canonical_valid = query(
                connection, case["valid_sql_template"].replace("{function}", canonical))
            canonical_error = query(
                connection, case["error_sql_template"].replace("{function}", canonical))
            cases.append({"target_function": target, "alias": alias,
                          "alias_absent": alias.casefold() not in registered,
                          "canonical_output": canonical_valid,
                          "canonical_error": canonical_error,
                          "unrelated": unrelated})
            continue
        if alias.casefold() not in registered:
            raise ValueError("Treatment SQL alias is absent from the runtime")
        canonical_valid = query(
            connection, case["valid_sql_template"].replace("{function}", canonical))
        alias_valid = query(
            connection, case["valid_sql_template"].replace("{function}", alias))
        canonical_error = query(
            connection, case["error_sql_template"].replace("{function}", canonical))
        alias_error = query(
            connection, case["error_sql_template"].replace("{function}", alias))
        output_equal = (canonical_valid.get("ok") is True
                        and canonical_valid == alias_valid)
        error_equal = (canonical_error.get("ok") is False
                       and alias_error.get("ok") is False
                       and normalized_error(canonical_error, (canonical, alias))
                       == normalized_error(alias_error, (canonical, alias)))
        cases.append({
            "target_function": target, "alias": alias,
            "source_forwarding": True,
            "canonical_output": canonical_valid, "alias_output": alias_valid,
            "output_equal": output_equal, "smoke": alias_valid.get("ok") is True,
            "canonical_error": canonical_error, "alias_error": alias_error,
            "error_equal": error_equal, "unrelated": unrelated,
        })
    print(json.dumps({"schema": "aideal.sedonadb_alias_control_payload.v1",
                      "mode": request["mode"], "cases": cases}, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
