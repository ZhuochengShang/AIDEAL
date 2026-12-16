"""Trusted scaffold used only by SedonaDB development paired controls."""
from contextlib import redirect_stdout
import io
import json
from pathlib import Path

from sedona_runtime import initialize_sedona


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
        "type": type(error).__module__ + "." + type(error).__qualname__,
        "message": str(error),
    }, sort_keys=True))
    raise
