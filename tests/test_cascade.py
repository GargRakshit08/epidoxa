from epidoxa.cascade import collapse
from epidoxa.custody import Doc


def test_echo_storm_collapses_while_independent_sources_stay_distinct():
    base_rumour = (
        "BREAKING: A17 auditors have flagged a serious accounting fraud and "
        "management is hiding the real numbers. Forward this to every investor you know."
    )
    echo_docs = [
        Doc(
            id="S00",
            kind="social",
            source="microblog-origin",
            domain="social.example",
            ts="2026-11-07T09:02:00",
            text=base_rumour,
            company="A17",
            trust="social",
        )
    ]
    for k in range(1, 13):
        variant = base_rumour.replace("BREAKING:", "ALERT" if k % 2 else "URGENT") + f" #{k}"
        echo_docs.append(
            Doc(
                id=f"S{k:02d}",
                kind="social",
                source=f"microblog-{k}",
                domain="social.example",
                ts=f"2026-11-07T09:{10 + k:02d}:00",
                text=variant,
                company="A17",
                trust="social",
            )
        )

    storm = collapse(echo_docs)
    assert storm.raw_sources == 13
    assert storm.n_eff == 1
    assert storm.echo_ratio == 13.0
    assert storm.verdict() == "QUARANTINED_ECHO_CASCADE"
    assert storm.clusters[0].origin.id == "S00"
    assert len(storm.graph_edges) >= 12

    independent_docs = [
        Doc(
            id="F17",
            kind="filing",
            source="nse",
            domain="nseindia.example",
            ts="2026-11-04T09:15:00",
            text="Quarterly filing for A17 shows revenue growth of 12.0% and net debt of 1.20x.",
            company="A17",
            trust="trusted_filing",
        ),
        Doc(
            id="T17",
            kind="transcript",
            source="call",
            domain="calls.example",
            ts="2026-11-05T11:00:00",
            text="Management call discussed order book guidance of ₹2,400 crore and expansion capex.",
            company="A17",
            trust="rss",
        ),
        Doc(
            id="N17",
            kind="news",
            source="broker",
            domain="brokerdesk.example",
            ts="2026-11-06T08:30:00",
            text="Analyst coverage highlights steady margin expansion across western export corridors.",
            company="A17",
            trust="rss",
        ),
    ]
    corroborated = collapse(independent_docs)
    assert corroborated.raw_sources == 3
    assert corroborated.n_eff == 3
    assert corroborated.echo_ratio == 1.0
    assert corroborated.verdict() == "CORROBORATED"
