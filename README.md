# Count on Canada

Ask about Canadian prices in plain English. Get an answer from Statistics Canada's numbers, along with the exact query behind it, so you can check its homework.

> "Have clothes become more expensive since 2019?"
>
> No, clothing and footwear has become cheaper since November 2019, down 0.9% as of November 2026.

> **Status:** the data, agent, MCP server and tests are built. The AI steps have had a dry run with Claude Haiku, but haven't been run through the API yet.

## The interesting bits

**SQL does the maths.** Language models are shaky at arithmetic, so the model only writes a query. SQLite does the calculating.

**The AI can look, but not touch.** The model's SQL is treated as untrusted. The database is read-only, SQLite itself refuses anything except reading, slow queries are stopped, and only 50 rows ever come back.

**It can't slip in a number.** Code checks every number in the final sentence. If one isn't in the question, the query or its result, the sentence is thrown away and you see the plain result instead.

**It knows what it doesn't know.** A price index shows how prices changed in one place. It can't say whether Ontario is dearer than Alberta, so the agent refuses to.

```
question -> write SQL -> run it safely -> write a sentence -> check the numbers
               ^              |
               '-- one fix ---'
```

## How good is it?

I wrote 20 questions, worked out the answers with my own SQL, and added 8 trick questions the data can't answer. One try each:

| Check | Result |
|---|---|
| Query returned the right numbers | 20 of 20 |
| Trick questions refused | 8 of 8 |
| Final sentence was right too | 19 of 20 |

**The one it got wrong:** "Did shelter costs rise faster than food?" It wrote "Yes, food rose faster than shelter". The numbers are right, but the answer is no. A number check can't catch that. Another sentence says prices are "28.2 times higher" than in 1914, when "28.2 times as high" is the correct way to put it.

Every question, query and answer is in [`eval/dry-run.json`](eval/dry-run.json).

### What to keep in mind

- **How the dry run worked:** a separate Claude Haiku helper ran both AI steps in batches. It saw the same instructions, but not the right answers. The live app handles one question at a time, so its scores may differ.
- **28 questions is a small test**, and I wrote them knowing what the data holds.
- I reworded the sentence instructions once, because the first version sounded stiff. The queries weren't rerun.
- I checked the data against 25 yearly averages that Statistics Canada publishes. 24 match exactly. The last is a rounding tie (160.85 against 160.9).

## Run it

You need Python 3.11 or newer.

```bash
pip install -r requirements-dev.txt
python -m pytest -q       # tests, no key needed
python -m eval.score      # the correct answers, no key needed
```

### Use it from an MCP app

The MCP server needs no API key, because the app you connect brings its own model. For Claude Desktop, add this to its config file, with your own folder path:

```json
{
  "mcpServers": {
    "count-on-canada": {
      "command": "python",
      "args": ["-m", "count_on_canada.server"],
      "env": {"PYTHONPATH": "/path/to/count-on-canada"}
    }
  }
}
```

### Score the live model

Set `ANTHROPIC_API_KEY` in your terminal, never in a file you commit. Then run `python -m eval.score --live`. This uses paid API calls.

## What's inside

| File | Job |
|---|---|
| `count_on_canada/data.py` | Loads the data and runs queries safely |
| `count_on_canada/agent.py` | Question to SQL to sentence, and the number check |
| `count_on_canada/server.py` | MCP server with two tools |
| `count_on_canada/llm.py` | The connection to Claude |
| `eval/` | Test questions, right answers and scoring |

## The data

- **Canada, all items:** monthly from January 1914.
- **Canada, by category** (food, shelter, energy and so on): mostly from 1949.
- **The ten provinces:** all items only, from September 1978.
- Everything runs to November 2026. There are no dollar prices, wages, rents, cities or territories.

Adapted from Statistics Canada, [Table 18-10-0004-01](https://www150.statcan.gc.ca/t1/tbl1/en/tv.action?pid=1810000401), Consumer Price Index, monthly, not seasonally adjusted, data to November 2026. This does not constitute an endorsement by Statistics Canada of this product. Used under the [Statistics Canada Open Licence](https://www.statcan.gc.ca/en/terms-conditions/open-licence), and copied from [DataHub's version](https://github.com/datasets/canada-cpi).
