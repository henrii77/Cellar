import hashlib
import json
import pathlib
import subprocess
import sys
import tempfile
import time

temp = tempfile.TemporaryDirectory()
d = pathlib.Path(temp.name)
exe = sys.executable
worker = str(pathlib.Path(__file__).resolve().parents[1] / "backend" / "worker.py")


def start():
    return subprocess.Popen(
        [exe, "-I", worker], stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True
    )


def ask(p, op, **kw):
    print(json.dumps(dict(op=op, **kw)), file=p.stdin, flush=True)


def wait(p, ev):
    events = []
    while True:
        s = p.stdout.readline()
        assert s, "exit"
        r = json.loads(s)
        events.append(r)
        if r["event"] == "error":
            print("ERR", r, flush=True)
        if r["event"] == ev:
            return events


def run(p, *src):
    ask(
        p,
        "run",
        folder=str(d),
        choice=choice,
        cells=[dict(cell=str(i), source=x) for i, x in enumerate(src)],
    )


def check(p, *src):
    run(p, *src)
    return [v["output"] for v in wait(p, "finished") if v["event"] == "output"]


p = start()
q = start()
try:
    ask(p, "discover", folder=str(d))
    choices = wait(p, "choices")[-1]["choices"]
    print("interpreters", len(choices))
    choice = next(x for x in choices if x["exe"] == exe)
    assert check(p, "x=40", "x+2")[-1]["data"]["text/plain"] == "42"
    assert check(q, "x")[-1]["ename"] == "NameError"
    print("isolated")
    run(p, "import time;time.sleep(60)")
    wait(p, "count")
    time.sleep(0.4)
    ask(p, "interrupt")
    print([e["event"] for e in wait(p, "finished")])
    ask(p, "restart", folder=str(d), choice=choice)
    wait(p, "finished")
    assert check(p, "x")[-1]["ename"] == "NameError"
    print("restart")
    src = [
        'import pandas as pd\nimport matplotlib.pyplot as plt\n\nvisits = pd.DataFrame({"Day": ["Mon", "Tue", "Wed", "Thu", "Fri"], "Visits": [12, 18, 14, 26, 31]})\nvisits',
        'ax = visits.plot.bar(x="Day", y="Visits", color="#457baf", legend=False, rot=0, figsize=(6, 2.6))\nax.set_title("Visits this week")\nplt.tight_layout()\nplt.show()',
    ]
    out = check(p, *src)
    print([list(o.get("data", {})) for o in out])
    if len(out) != 2:
        print(str(out)[:500])
    assert "text/html" in out[0]["data"] and "image/png" in out[1]["data"]
    for o in out:
        ask(p, "render", key="a", output=o)
        print("png", wait(p, "render")[-1]["width"])
    ask(p, "render", key="table", output=out[0],
        theme=dict(em=10, width=960, foreground="#ffffff", background="#222222"))
    assert "Mon" in wait(p, "render")[-1]["table"]
    ask(p, "copy", key="a", output=out[0])
    assert "Mon" in wait(p, "copy")[-1]["text"]
    book = dict(
        nbformat=4,
        nbformat_minor=5,
        metadata={
            "kernelspec": {"name": "python3", "language": "python", "display_name": "Python 3"}
        },
        cells=[
            dict(
                cell_type="markdown",
                id="intro",
                metadata={},
                source="# Visits this week\nUse **Shift+Enter** to run a cell and advance. Select the bundled Python kernel to run this example.",
            )
        ]
        + [
            dict(
                cell_type="code",
                id=key,
                metadata={},
                execution_count=i + 2,
                source=x,
                outputs=[out[i]],
            )
            for i, (key, x) in enumerate(zip(["table", "plot"], src))
        ],
    )
    path = d / "example.ipynb"
    ask(
        p,
        "save",
        path=str(path),
        book=book,
        expected=hashlib.sha256(path.read_bytes()).hexdigest() if path.exists() else None,
        revision=0,
    )
    wait(p, "saved")
    ask(p, "save", path=str(path), book=book, expected="conflict", revision=1)
    assert "changed" in wait(p, "error")[-1]["message"]
    print("save and conflict OK")
    run(q, "import os; os._exit(1)")
    wait(q, "finished")
    assert check(q, "2+2")[-1]["data"]["text/plain"] == "4"
    print("crash recovery OK")
finally:
    for child in (p, q):
        ask(child, "close")
        child.wait(timeout=10)
