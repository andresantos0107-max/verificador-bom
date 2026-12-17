from pathlib import Path

from streamlit.testing.v1 import AppTest

PAINEL = Path(__file__).resolve().parents[1] / "app" / "painel.py"


def test_painel_roda_sem_erros():
    at = AppTest.from_file(str(PAINEL), default_timeout=60).run()
    at.sidebar.selectbox[0].set_value("heuristica")
    at.sidebar.button[0].click().run()
    assert not at.exception
    assert at.metric[0].value == "BLOQUEADO"
