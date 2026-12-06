"""Hand-written retrieval queries. gold = chunk keys that correctly answer the query."""

QUERIES: list[dict[str, object]] = [
    {
        "q": "How much compensation am I owed for a flight under 1500 km?",
        "gold": ["eu261:Article 7(1)"],
    },
    {
        "q": "compensation amount for flights of more than 3500 kilometres",
        "gold": ["eu261:Article 7(1)"],
    },
    {
        "q": "when can the airline cut the compensation by half after offering another flight",
        "gold": ["eu261:Article 7(2)", "sturgeon:para 63"],
    },
    {"q": "how is the distance for compensation measured", "gold": ["eu261:Article 7(4)"]},
    {
        "q": "my flight was cancelled and I was told only three days before",
        "gold": ["eu261:Article 5(1)"],
    },
    {
        "q": "informed of the cancellation at least two weeks before departure",
        "gold": ["eu261:Article 5(1)"],
    },
    {
        "q": "airline not obliged to pay compensation extraordinary circumstances could not have been avoided",
        "gold": ["eu261:Article 5(3)"],
    },
    {
        "q": "who has to prove the passenger was told about the cancellation",
        "gold": ["eu261:Article 5(4)"],
    },
    {"q": "free meals, refreshments and hotel accommodation", "gold": ["eu261:Article 9(1)"]},
    {"q": "two free telephone calls or emails", "gold": ["eu261:Article 9(2)"]},
    {
        "q": "delay of three hours or more on intra-Community flights over 1500 km assistance",
        "gold": ["eu261:Article 6(1)"],
    },
    {
        "q": "reimbursement of ticket within seven days or re-routing",
        "gold": ["eu261:Article 8(1)"],
    },
    {
        "q": "passengers denied boarding against their will must be compensated immediately",
        "gold": ["eu261:Article 4(3)"],
    },
    {
        "q": "call for volunteers to give up their reservation in exchange for benefits",
        "gold": ["eu261:Article 4(1)"],
    },
    {
        "q": "regulation applies to passengers departing from an airport in a Member State",
        "gold": ["eu261:Article 3(1)"],
    },
    {
        "q": "must present for check-in 45 minutes before the published departure time",
        "gold": ["eu261:Article 3(2)"],
    },
    {"q": "definition of denied boarding", "gold": ["eu261:Article 2(j)"]},
    {
        "q": "what does cancellation mean non-operation of a planned flight",
        "gold": ["eu261:Article 2(l)"],
    },
    {
        "q": "meteorological conditions and security risks as extraordinary circumstances",
        "gold": ["eu261:Recital 14"],
    },
    {
        "q": "air traffic management decision causing a long or overnight delay",
        "gold": ["eu261:Recital 15"],
    },
    {
        "q": "placed in a lower class than the ticket, reimburse 30 50 or 75 percent",
        "gold": ["eu261:Article 10(2)"],
    },
    {"q": "can a contract clause waive the passenger's rights", "gold": ["eu261:Article 15(1)"]},
    {"q": "passenger with reduced mobility priority carriage", "gold": ["eu261:Article 11(1)"]},
    {
        "q": "court ruling: delayed passengers can claim compensation if they arrive three hours late",
        "gold": ["sturgeon:para 61", "sturgeon:para 69"],
    },
    {
        "q": "is a technical problem with the aircraft an extraordinary circumstance",
        "gold": ["sturgeon:para 72", "sturgeon:para 70"],
    },
    {
        "q": "denied boarding compensation 200% of basic fare maximum INR 10,000",
        "gold": ["dgca:3.2.2"],
    },
    {
        "q": "cancellation compensation INR 5,000 for block time up to one hour",
        "gold": ["dgca:3.3.2"],
    },
    {
        "q": "no compensation when passenger gave no email id or phone number at booking",
        "gold": ["dgca:3.3.3"],
    },
    {
        "q": "no compensation for cancellations caused by extraordinary circumstances beyond airline control",
        "gold": ["dgca:3.3.4", "dgca:1.4"],
    },
    {
        "q": "meals if delay is 2 hours or more and block time is up to 2.5 hours",
        "gold": ["dgca:3.4.1"],
    },
    {
        "q": "domestic flight delayed more than 6 hours alternate flight within 6 hours or full refund",
        "gold": ["dgca:3.4.2"],
    },
    {
        "q": "hotel accommodation delay over 24 hours or flights scheduled between 2000 and 0300",
        "gold": ["dgca:3.4.3"],
    },
    {
        "q": "airline need not provide facilities when delay is due to extraordinary circumstances",
        "gold": ["dgca:3.4.4"],
    },
    {"q": "downgraded to lower class domestic sector 75% of ticket cost", "gold": ["dgca:3.5.1"]},
    {"q": "compensation paid by foreign carriers operating to India", "gold": ["dgca:3.6.1"]},
    {"q": "file a grievance on Air Sewa", "gold": ["dgca:3.9.2"]},
    {"q": "what is block time", "gold": ["dgca:2.9"]},
    {
        "q": "air traffic control, weather and security causes airline not liable for compensation",
        "gold": ["dgca:1.5", "dgca:1.4"],
    },
    {
        "q": "meals and refreshments, and hotel accommodation including transfers, free of charge",
        "gold": ["dgca:3.8.1"],
    },
    {
        "q": "full refund of airfare when the carrier cancels and the consumer declines rebooking",
        "gold": ["us260:§ 260.6(a)"],
    },
    {
        "q": "what is a significantly delayed or changed flight three hours domestic six hours international",
        "gold": ["us260:§ 260.2 Significantly delayed or changed flight"],
    },
    {
        "q": "travel credit or voucher as an alternative to a refund must be valid five years",
        "gold": ["us260:§ 260.6(c)"],
    },
    {
        "q": "how many business days to issue a prompt refund",
        "gold": ["us260:§ 260.2 Prompt refund", "us260:§ 260.10"],
    },
    {
        "q": "Series M Part IV Rev 4 facilities for denied boarding cancellation and delays",
        "gold": ["dgca:3.4.1", "dgca:3.2.2", "dgca:3.3.2"],
    },
]
