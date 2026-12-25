"""Each model returns the expected wait in seconds for someone reaching a stop at time `at`.

`con` is a DuckDB connection with the table described in sql/waits.sql. Only use buses that passed before `at`.
"""


def promised(con, shape_id, stop_id, at):
    """The score to beat: the time until the next bus due on the timetable."""
    raise NotImplementedError


def model(con, shape_id, stop_id, at):
    """Your prediction, from when the last buses really passed."""
    raise NotImplementedError


MODELS = {"promised": promised, "model": model}
