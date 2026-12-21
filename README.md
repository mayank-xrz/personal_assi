# Study desk

**Module 5 · L29 · Devise the architecture for a personal assistant agent**

First-year B.Tech · Computer Science and Engineering

Study desk turns a natural-language goal into a sequence of actions. For example, it can look up recursion, find three free study periods and prepare an email containing the resulting timetable. The student sees the exact message and decides whether to proceed.

The calendar, tasks, preferences and reminders work locally. The mailbox simulates delivery. The default mode needs no API key and makes no external requests. Online mode adds public research and optional language-model planning.

[Project report and viva notes](output/pdf/Study-desk-report.pdf) · [Architecture diagram](docs/architecture.svg) · [Sample evaluation](docs/evaluation.txt)

![Dashboard showing an example task, a study group meeting and preferred study time](docs/dashboard.png)

## Run the project

Use Python 3.11 or newer with SQLite support. Open a terminal in the folder containing `requirements.txt`. The initial dependency installation needs access to a Python package index.

**Linux or macOS**

```bash
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
python -m assistant --web
```

**Windows PowerShell**

```powershell
py -3 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe -m assistant --web
```

Open [http://127.0.0.1:8765/](http://127.0.0.1:8765/) on the same computer. Stop the server with Ctrl+C. Add `--port 8766` if the default port is busy. In later commands, Windows users can replace `python` with `.\.venv\Scripts\python.exe` to use the virtual environment directly.

- **Terminal interface** — Run `python -m assistant` and type `exit` to finish.
- **Disposable demo** — Run `python -m assistant --web --db :memory:`. All data disappears when this process exits.
- **Persistent use** — Both interfaces default to `study.sqlite3` in the current directory. Keep that file private. Use `--db another.sqlite3` for a separate profile.

## A two-minute demonstration

Start with the disposable demo. Enter each line as a separate request.

```text
Remember I study at 4 pm
Schedule a team meeting tomorrow at 4 pm for 30 minutes
Research recursion, plan 3 days of study, then email the plan to priya@example.com
```

1. The first line changes the preferred study time to 16:00. The second reserves tomorrow's 16:00–16:30 slot.
2. The planner decomposes the final request into the following three calls. The numbers in `$1` and `$2` refer to earlier results in this request.

```json
[
  {"tool":"research", "args":{"query":"recursion"}},
  {"tool":"study_plan", "args":{"topic":"recursion", "days":3, "resource":"$1"}},
  {"tool":"send_email", "args":{"to":"priya@example.com", "subject":"Study plan for recursion", "body":"$2"}}
]
```

3. The research agent supplies a course note. The task agent reads the 45-minute session preference and asks the calendar for free slots. It tries later starts in 15-minute increments on busy days.

| Day | Local study time | Activity |
|---|---|---|
| Tomorrow | 16:30–17:15 | Summarise three key ideas |
| Day 2 | 16:00–16:45 | Draw the calls for factorial(4) and mark the base case |
| Day 3 | 16:00–16:45 | Take a closed-book quiz and correct mistakes |

4. The executor saves all three sessions together. It substitutes the actual timetable into the email body and pauses. The Sent folder is still empty.
5. Choose **Approve** to record one simulated send or **Decline** to skip it. The earlier sessions remain in either case. Check with `Show sent emails` and `Show my calendar`. No message leaves the computer.

## More requests to try

| Goal | Example |
|---|---|
| Add and finish a to-do | `Add task Finish lab report due tomorrow` → `Show my tasks` → `Complete task 1` |
| Schedule a reminder | `Remind me to pack my laptop tomorrow at 9 am` or `Remind me to stretch in 5 minutes` |
| Check the mailbox | `Show my inbox` → `Read email 1` |
| Save a draft | `Draft email to priya@example.com about Lab: Please share your notes` → `Show my drafts` |
| Prepare a send | `Send email to priya@example.com about Lab: I will bring the notebook.` |
| Personalise | `Remember my name is Sam` → `I prefer 30 minute sessions` → `What do you remember?` |
| Use conversation memory | `Research binary search` → `Study that for 2 days` |
| Make a timetable | `Make a study plan for arrays for 3 days` |
| Query a package | `Research the Python package numpy` |

The arrows above separate requests. To chain instructions in a single request, use the word `then`. A direct draft or send treats everything after the subject separator as message text. In offline mode, “email the plan” needs a study plan earlier in the same request. Use today, tomorrow or YYYY-MM-DD and times like 4 pm or 16:00. If asked for clarification, repeat the complete request with the missing details.

## Architecture and communication

![Control flow, memory, approval, error handling and result paths between the agents](docs/architecture.svg)

The agents are Python modules in one process. They communicate through function calls and structured data. One optional model call proposes a plan. Local code controls permissions, scheduling and execution.

| # | Component | Responsibility and implementation |
|---|---|---|
| 1 | User interface | `__main__.py`, `server.py` and `web/` collect requests and display step states, results, reminders and approval prompts. |
| 2 | LLM reasoning engine | `planner.propose` supplies the request, local time, preferences and recent topics to the OpenAI Responses API. The model selects actions and arguments using the supplied function schema. |
| 3 | Planning agent | `planner.plan` chooses the configured reasoning path. `offline.plan` recognises common phrases with deterministic rules. Both produce an ordered list of up to eight steps. |
| 4 | Orchestrator agent | `orchestrator.Assistant` owns the active run, coordinates planning and review, serialises requests, saves history and resumes approved actions. |
| 5 | Specialised agents | `agents/calendar.py` checks availability and fires reminders. `email.py` manages a local mailbox. `research.py` looks up facts. `tasks.py` manages to-dos and books personalised study blocks through the calendar. |
| 6 | Tool calling | `tools.json` defines 14 functions, argument types and approval policy. `registry.py` validates inputs and maps allowed functions to Python. The executor awaits the research tool separately. |
| 7 | Memory system | `memory.Store` keeps five recent turns in a deque. SQLite retains history, preferences, tasks, events and mail across restarts. The current run holds intermediate outputs in memory. |
| 8 | Reflection agent | `reflection.py` checks plans, repairs missing links to matching research, suggests a free time after a clash and removes duplicate evidence from summaries. |
| 9 | Execution engine | `execution.execute` resolves earlier results, validates the final arguments and calls each specialist in order. Completed steps are skipped on resume. |
| 10 | Error handling | Invalid plans stop before tool execution. Timeouts and retryable research failures get one retry, then a local lookup. A failed step stops the rest. The result identifies partial progress. |
| 11 | Human in the loop | Each simulated send pauses with the resolved recipient, subject and body. A one-use token binds the decision to the stored action. An approval cannot replace its arguments or authorise a later send. |

**Message flow.** Both interfaces call `Assistant.ask(message)`. The online model returns a single `submit_plan` function call containing the ordered steps. Validation also applies to offline steps. Specialists return a dictionary with `text` and, where useful, fields such as `task_id` or `sessions`. Each step records its tool, arguments, status, text and attempt count. A result can feed a later `resource` or `body` field. Tool text is treated as data and is never executed as an instruction.

The dashboard uses `POST /api/ask`, `POST /api/approve`, `GET /api/state` and `POST /api/reminders`. Approval sends only a token and a Boolean. The server keeps pending decisions in memory. Reloading the page restores the preview. Restarting the process discards pending decisions and preserves committed work in a file-backed database.

## Optional online mode

Run `python -m assistant --online --web` to allow live research. With no key, the local planner still works. Package queries use the [PyPI JSON API](https://docs.pypi.org/api/json/). Other public topics use [Wikipedia search](https://www.mediawiki.org/wiki/API:Search). A live result includes a source URL. A local fallback is labelled.

For model planning, set `OPENAI_API_KEY` in the process environment before using `--online`. The SDK reads it directly. The following Bash example hides the value while typing and avoids putting the key in shell history.

```bash
read -rs -p "API key: " OPENAI_API_KEY
export OPENAI_API_KEY
python -m assistant --online --web
unset OPENAI_API_KEY
```

In PowerShell 7, use `$env:OPENAI_API_KEY = Read-Host -MaskInput "API key"` before launching. Remove it afterwards with `Remove-Item Env:OPENAI_API_KEY`. The default model is `gpt-4.1-mini`. Override `OPENAI_MODEL` with a model supporting [Responses API function calling](https://platform.openai.com/docs/guides/function-calling). The SDK uses a 20-second timeout and one retry for eligible errors. On a connection or API failure, the assistant reports the fallback and tries local planning. An invalid returned plan triggers clarification.

**Privacy.** Default offline mode ignores the API key. Online model planning sends the current request, local time, preferences and recent topic names with `store=False`. A request can contain personal details. Previous full prompts and answers are excluded from model context. Online research sends the search query to the selected public service. Use only public topics. Keep credentials out of chat, screenshots and source files. `.env.example` documents variable names only. The application does not load an environment file automatically.

## Evaluation

```bash
python -m unittest discover -v
python evaluate.py
```

The automated tests cover parsing, state persistence, overlap checks, rollback, approval binding, simulated SDK responses, retries and fallback. The benchmark runs seven fixed requests against an in-memory store with the clock set to 14 September 2026 at 08:00. It checks state independently using SQL and the preference store. Only the expected simulated message receives programmatic approval inside the benchmark.

| Metric | Calculation | One offline run, Python 3.12.14 |
|---|---|---|
| Tool selection accuracy | Requests with the exact ordered tool list / 7 | 7/7 (100%) |
| Exact call accuracy | Requests matching every tool and resolved argument / 7 | 7/7 (100%) |
| Task completion rate | Requests with completed status, expected approval behaviour and correct stored outcome / 7 | 7/7 (100%) |
| Latency | Wall-clock time per request including simulated approval | Median 1.187 ms, p95 2.737 ms |
| API cost | Total model tokens and charges for the suite | 0 input, 0 output, USD 0 |

These results describe the [seven scripted cases](docs/evaluation.txt). They cannot estimate accuracy on unseen language or live service latency. With seven observations the nearest-rank p95 is the maximum. Timings vary by machine. UI latency excludes time spent waiting for a human. Tests use simulated model transport. A live PyPI lookup was verified separately.

For a live estimate set `INPUT_USD_PER_MILLION` and `OUTPUT_USD_PER_MILLION` to the chosen model's current rates. Estimated USD = (input tokens × input rate + output tokens × output rate) / 1,000,000. Missing rates or unreported usage produce an unknown estimate. Cache discounts, retries without usage data and other service charges are outside this estimate.

## Design choices and boundaries

- **Ordered execution** makes dependencies and approval decisions easy to trace. Independent actions also wait their turn. `asyncio` handles network waits and terminal reminders without requiring a distributed system.
- **Local storage** simplifies setup and makes schedules persistent. SQLite data is unencrypted. This is a single-user loopback app with no account login. Keep it on a trusted computer.
- **Transactional study planning** prevents half a timetable being saved. Each day starts at the preferred time or later and ends by midnight. If any day fails, that plan rolls back. Separate completed steps from earlier in the request remain saved.
- **Language and research limits** include a finite offline grammar, a small set of course notes and possible mistakes in online plans. Schema checks validate structure and cannot prove that every proposed action matches the student's intent. Check results before relying on them.
- **Local time and notifications** use the computer's wall clock with minute precision. The dashboard polls every 20 seconds while idle. The terminal checks every 15 seconds. Missed reminders appear when polling resumes. There is no operating-system push notification, time-zone conversion, external calendar sync or real email delivery.

## Project structure

```text
personal_assi/
├── assistant/
│   ├── __init__.py
│   ├── __main__.py        Terminal and launch options
│   ├── server.py          Local HTTP interface
│   ├── web/               HTML, CSS, JavaScript and icon
│   ├── orchestrator.py    Request and approval lifecycle
│   ├── planner.py         Model integration and mode selection
│   ├── offline.py         Natural-language rules
│   ├── reflection.py      Checks, corrections and feedback
│   ├── execution.py       Ordered tool execution
│   ├── registry.py        Allowed functions and validation
│   ├── tools.json         Tool contracts
│   ├── memory.py          SQLite store and recent turns
│   └── agents/            calendar.py, email.py, research.py, tasks.py
├── tests/                 Planner, scheduling, workflow and API tests
├── docs/                  Diagram, dashboard, evaluation and coursework note
├── output/pdf/            Printable project report
├── evaluate.py            Offline benchmark
├── .env.example           Variable names without credentials
├── requirements.txt
├── README.md
└── LICENSE
```

## Viva summary

“Study desk breaks a student request into ordered actions. The orchestrator supplies context and gives the plan to an executor. Specialist agents share results through validated function calls. For example, a study session moves around an existing meeting, and its final time appears in the email preview. The student controls delivery. SQLite preserves preferences and history, and reflection checks the output against the actions that actually finished.”

The project retains its [MIT licence](LICENSE). The [coursework note](docs/coursework.md) records how assistance was used. Apply your department’s disclosure rules when preparing a submission.
