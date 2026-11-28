# Gate tests

`scripts/gate.sh` runs `pytest -m gate` inside the container. Each lane owns one file here and nobody edits another lane's file:

| File | Owner |
|---|---|
| `test_gate_app.py`, `test_gate_voice.py` | Aryaman |
| `test_gate_data.py` | Rushil (covered by Shubhra) |
| `test_gate_web.py` | Shubhra |
