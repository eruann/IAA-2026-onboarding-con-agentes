from onboarding.ui import screens


def test_la_fecha_del_canje_es_la_del_dia_local() -> None:
    # 01:30 UTC del 2 de diciembre son las 22:30 del 1 en Buenos Aires
    assert screens._local_date("2026-12-02T01:30:00+00:00") == "01/12/2026"


def test_de_dia_la_fecha_local_coincide_con_la_de_utc() -> None:
    assert screens._local_date("2026-12-01T15:42:32.140707+00:00") == "01/12/2026"
