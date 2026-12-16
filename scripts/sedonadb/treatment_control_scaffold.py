"""Trusted scaffold used only by SedonaDB development paired controls."""
from contextlib import redirect_stdout
import io
import json
from pathlib import Path

from sedona_runtime import initialize_sedona


def error_details(error):
    return {"type": type(error).__module__ + "." + type(error).__qualname__,
            "message": str(error)}


def visible_sql_error(terminal):
    """Keep the single native SQL error visible in a model's assertion traceback."""
    if not isinstance(terminal, AssertionError):
        return terminal
    error, found, seen = terminal, [], set()
    while error is not None and id(error) not in seen:
        seen.add(id(error))
        if error_details(error)["type"] == "sedonadb._lib.SedonaError":
            found.append(error)
        if error.__cause__ is not None:
            error = error.__cause__
        elif not error.__suppress_context__:
            error = error.__context__
        else:
            break
    if len(found) == 1 and str(found[0]) and str(found[0]) in str(terminal):
        return found[0]
    return terminal


sd = initialize_sedona().connect()
captured = io.StringIO()
try:
    with redirect_stdout(captured):
        # AIDEAL_CONTROL_CODE
        pass
    Path("result.txt").write_text(captured.getvalue())
    print(captured.getvalue(), end="")
    print("__AIDEAL_REACHED__")
except BaseException as error:
    print(captured.getvalue(), end="")
    print("__AIDEAL_ERROR__" + json.dumps({
        **error_details(visible_sql_error(error)),
        "terminal": error_details(error),
    }, sort_keys=True))
    raise
