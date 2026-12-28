import asyncio
import json

import pytest

from count_on_canada import agent as A
from count_on_canada.data import Prices, QueryError
from eval.score import matches, read, truth


@pytest.fixture(scope="session")
def prices():
    return Prices()


class FakeLLM:
    def __init__(self, *replies):
        self.replies, self.asked = list(replies), []

    def fill(self, system, user, form):
        self.asked.append(user)
        reply = self.replies.pop(0)
        assert isinstance(reply, form)
        return reply


GOOD = A.Query(answerable=True, sql="SELECT cpi FROM prices WHERE place='Ontario' AND month='2024-01'")


# data ------------------------------------------------------------------
@pytest.mark.parametrize("item, official", [  # Statistics Canada, Table 18-10-0005-01, released 2026-01-19
    ("All items", [141.6, 151.2, 157.1, 160.9, 164.2]),
    ("Food", [157.5, 171.5, 184.3, 189.3, 195.3]),
    ("Shelter", [152.7, 163.3, 172.5, 182.3, 187.8]),
    ("Clothing and footwear", [94.1, 95.4, 96.4, 93.3, 93.8]),
    ("Transportation", [151.4, 167.5, 169.0, 171.7, 172.3]),
])
def test_yearly_averages_match_the_official_table(prices, item, official):
    found = prices.query(f"SELECT AVG(cpi) FROM prices WHERE place='Canada' AND item='{item}' AND year BETWEEN 2021 AND 2025 GROUP BY year ORDER BY year")["rows"]
    assert [r[0] for r in found] == pytest.approx(official, abs=0.0501)  # half a decimal place


def test_every_place_and_month_is_there(prices):
    assert prices.query("SELECT COUNT(DISTINCT place) FROM prices")["rows"] == [[11]]
    assert prices.query("SELECT COUNT(*) FROM prices WHERE place='Canada' AND item='All items'")["rows"] == [[1355]]


# safety ----------------------------------------------------------------
@pytest.mark.parametrize("sql", [
    "DROP TABLE prices", "DELETE FROM prices", "UPDATE prices SET cpi = 0", "CREATE TABLE x (a)", "PRAGMA table_info(prices)",
    "ATTACH DATABASE '/tmp/x.db' AS x", "SELECT 1; DROP TABLE prices", "SELECT * FROM sqlite_master",
    "SELECT load_extension('x')", "SELECT hex(zeroblob(1000000000))", "", "not sql", "SELECT 1" + " " * 3000,
])
def test_anything_but_a_plain_read_is_refused(prices, sql):
    with pytest.raises(QueryError):
        prices.query(sql)
    assert prices.query("SELECT COUNT(*) FROM prices")["rows"][0][0] > 10_000


def test_a_runaway_query_is_stopped(prices):
    with pytest.raises(QueryError, match="interrupted"):
        prices.query("SELECT COUNT(*) FROM prices a, prices b, prices c")


def test_long_results_are_cut_and_say_so(prices):
    result = prices.query("SELECT * FROM prices")
    assert len(result["rows"]) == 50 and result["cut_short"]


# agent -----------------------------------------------------------------
def test_a_good_answer_comes_with_its_query(prices):
    out = A.ask("Ontario in January 2024?", prices, FakeLLM(GOOD, A.Sentence(text="Ontario's index was 159.3 in January 2024.")))
    value = out["result"]["rows"][0][0]
    assert out["known"] and out["sql"] == GOOD.sql and isinstance(value, float)


def test_a_made_up_number_never_reaches_the_reader(prices):
    out = A.ask("Ontario in January 2024?", prices, FakeLLM(GOOD, A.Sentence(text="It was 999.9.")))
    assert "999.9" not in out["text"] and out["result"]["rows"]


def test_a_broken_query_gets_one_more_try(prices):
    llm = FakeLLM(A.Query(answerable=True, sql="SELECT nope FROM prices"), GOOD, A.Sentence(text="Done."))
    assert A.ask("?", prices, llm)["known"] and "no such column" in llm.asked[1]


def test_two_broken_queries_mean_no_answer(prices):
    bad = A.Query(answerable=True, sql="DROP TABLE prices")
    assert not A.ask("?", prices, FakeLLM(bad, bad))["known"]


def test_it_can_say_the_data_does_not_know(prices):
    out = A.ask("Which province costs most?", prices, FakeLLM(A.Query(answerable=False, why_not="An index can't compare places.")))
    assert not out["known"] and out["text"] == "An index can't compare places."


# scoring and MCP -------------------------------------------------------
def test_every_test_question_has_an_answer(prices):
    for item in read("questions.jsonl"):
        expected = truth(item, prices)
        assert expected and None not in expected, item["q"]
        assert matches(expected, {"rows": [expected]}) and not matches(expected, {"rows": [["nope", 12345.6]]})


def test_the_mcp_server_offers_both_tools():
    from count_on_canada.server import describe_data, query_prices

    assert "cannot say which place is more expensive" in describe_data()
    assert json.loads(query_prices("SELECT COUNT(DISTINCT place) AS n FROM prices"))["rows"] == [[11]]
    assert "error" in json.loads(query_prices("DROP TABLE prices"))


def test_a_real_mcp_client_can_connect():
    import sys

    from mcp import ClientSession, StdioServerParameters
    from mcp.client.stdio import stdio_client

    async def talk():
        async with stdio_client(StdioServerParameters(command=sys.executable, args=["-m", "count_on_canada.server"])) as (r, w), ClientSession(r, w) as session:
            await session.initialize()
            tools = {t.name for t in (await session.list_tools()).tools}
            reply = await session.call_tool("query_prices", {"sql": "SELECT MAX(month) FROM prices"})
            return tools, reply.content[0].text

    tools, text = asyncio.run(talk())
    assert tools == {"describe_data", "query_prices"} and "2026-11" in text


def test_naming_the_year_before_is_not_made_up():
    result = {"columns": ["month", "inflation_pct"], "rows": [["2022-06", 8.1]]}
    assert not A.made_up("Inflation was 8.1% in June 2022 compared with June 2021.", "When was inflation highest?", "", result)
    assert A.made_up("Inflation was 8.3% in June 2022.", "When was inflation highest?", "", result) == {8.3}
