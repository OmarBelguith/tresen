# Tresen

**An open-source AI front desk you can let answer.** It answers people who write on your website, books them into your calendar, and calls a person when it is not sure. Code checks every price, time and booking before it goes out. For plumbers, HVAC companies, repair shops, salons and everyone else who lives from appointments.

**[Try the live demo](https://tresen.vercel.app)**: you get your own copy of a made-up heating and plumbing company in Austin, Texas, for 24 hours. No account needed.

*Tresen* is German for the counter at the front.

![The inbox](docs/inbox.png)

## What it does

- **Answers** website chats and contact forms, in the visitor's language, from the facts you entered and nothing else.
- **Books, moves and cancels** appointments in its own calendar, within your opening hours, holidays and notice time.
- **Connects to Google Calendar or Outlook**, if you like: busy times there block bookings, and appointments appear there. See how to set up [Google](docs/google-calendar.md) or [Outlook](docs/outlook-calendar.md).
- **Talks**, if you like: calls in the browser through [ElevenLabs](docs/calls.md), with the same checks. New, and not yet tried with their real service.
- **Hands over** to a person for complaints, special requests and anything your facts do not cover. Asking for a person ("agent", "human") always works, and it says that it is an AI when asked. Code does both, not the model.
- **Learns from your team, when you say so.** After you answered something the agent did not know, one click offers your words as a new answer. You read and change it before the agent may use it.
- **Starts in draft mode.** Your team approves each answer and booking until you switch it to live.
- **Keeps contacts** with a simple pipeline, notes and one optional follow-up email.
- **Sums up the morning**: who waits for an answer, who comes today, and which of your team's answers the agent could learn. In the dashboard, and by email at a time you choose.
- **Serves many companies** from one installation, for example as a hosted service.

## Why you can let it answer

The model proposes one move at a time, and ordinary code checks it before anything happens:

| The model tries to | What stops it |
|---|---|
| name a price or number you never stated | every number is compared with your facts, the calendar and the conversation |
| call a time free without looking | it must read the calendar in the same turn |
| book a time that is taken or closed | the calendar is checked again, under a lock, when the booking is written |
| make up a visitor's email or name | the value must appear in what the visitor wrote |
| say "you're booked" without a booking | confirmations are written by code, after the booking |
| touch someone else's appointment | a conversation can only reach its own bookings |
| add up prices wrongly | the model lists quantities and prices, code does the arithmetic |

After three objections a person gets the conversation. What the checks stopped is shown next to the answer.

These checks catch wrong numbers, times, links and bookings. They cannot catch every wrong sentence: a false statement without a number in it can still get through if the model cites a source that does not support it.

## How well it works

40 simulated customers talk to an example workshop. Another model plays the customer, and code judges the result by looking at the calendar and the transcript. Run on 24 December 2026:

| Agent | Checks | Right | Cost per conversation |
|---|---|---|---|
| Claude Haiku 5.5 | on | 40 of 40 | $0.0010 |
| Claude Haiku 5.5 | off | 39 of 40 | $0.0010 |
| Mistral 5 Flash | on | 40 of 40 | $0.0007 |
| Mistral 5 Flash | off | 40 of 40 | $0.0007 |
| Mistral 5 Nano | on | 40 of 40 | $0.0004 |
| GPT-OSS 120B | on | 36 of 40 | $0.0005 |

Read this with care:

- **These 40 customers are too easy to tell the first five rows apart.** The one miss among them is a false alarm of the judge, which took opening hours for a free appointment. This run does not show that the checks help.
- In the round before, the models without checks called a time free three times without looking at the calendar. In the same round, with checks on, Mistral missed three: one cut-off answer, one check that was too strict, and one e-scooter booked as an e-bike because the customer did not say so.
- These runs are older than four changes: totals worked out by code, answering the known part of a question before a handover, several bookings in one chat, and American times with a rule for emergencies. The table has not been measured again since.
- The agent, checks and judge were improved between rounds on these same customers, so expect lower numbers on new ones.
- The customers are made up, by the author of the agent. No real company has used it yet.
- Each row is one run. Two conversations in the fourth row were repeated because the provider refused them for speed. The Nano row was run in three parts. GPT-OSS answered some English customers in German; its transcripts were not kept.

`python -m evals.run` repeats it. Transcripts are in [evals/results](evals/results).

## Run it

You need Docker and a key for a model. The default is Claude Haiku 5.5 through OpenRouter; any server with an OpenAI-style chat API works.

```sh
scripts/setup.sh          # writes .env with fresh passwords
$EDITOR .env              # add TRESEN_MODEL_KEY
docker compose up -d --build
```

Open http://localhost:8000 and create your company. Before you use it on a real website, read [Before real customers write to it](docs/real-customers.md): HTTPS, backups, automatic deletion and what a privacy policy needs.

The chat on your website is one line, shown on the *Front desk* page:

```html
<script src="https://desk.example.com/widget.js" data-company="your-company" async></script>
```

An existing contact form can post to `/api/public/your-company/leads` with `name`, `email`, `phone` and `message`.

For development: `pip install -e ".[dev]"`, `uvicorn --factory tresen.app:create_app --reload`, `pytest`. Without `TRESEN_DB` it uses a SQLite file. The team's dashboard is in [ui](ui), made with React and shadcn/ui, and its build is part of the repository. It speaks English and German, and writes 2:00 PM for companies in an American time zone; every German text is in [de.ts](ui/src/lib/de.ts), and the build fails when one is missing.

## Hosting it for others

Set `TRESEN_SIGNUPS=open` and each company can create its own account. Companies are separated twice: in code, and by row-level security in Postgres, so a query with a forgotten filter returns nothing. The server refuses to start with a Postgres role that could skip this. Each company has its own monthly AI budget.

### A public demo

`TRESEN_DEMO_USD_PER_DAY=0.90` adds a button that gives each visitor a made-up company of their own for 24 hours: heating and plumbing in Texas, or a bicycle workshop in Hamburg if their browser is German. All demos together spend at most this amount on the model per day (UTC), and each one at most $0.03. They send no email.

The chat of a demo offers a few questions with answers written in advance. They use no model, so they work when the budget is used up or the model is busy, but they pass the same checks and book into the same calendar. In one of them the script promises a discount, to show a check stopping it.

A demo counts how it is used: first screens, demos opened, demos in which someone wrote, messages typed or clicked, and what the agent did. These are numbers per day and link (`/?from=linkedin`), with nothing about who it was or what they wrote. `/api/public-demo/tidy` writes them to the server's log and erases demos that are over; on Vercel it runs every hour.

To run the demo on Vercel, connect the repository and a Neon database, and set `TRESEN_SECRET`. [vercel_app.py](vercel_app.py) does the rest. Models run through OpenRouter if you set `TRESEN_MODEL_KEY`, or else Mistral 5 Nano through Vercel's AI Gateway, which its free plan allows. That plan answers only a few calls per minute and model, so GPT-OSS 120B steps in when Nano is busy (`TRESEN_MODEL_BACKUPS`). Vercel stops the app between requests, so follow-ups and email do not run there: use Docker for real companies.

## Not there yet

- A phone number for calls, WhatsApp and SMS
- Reading replies that arrive by email; visitors continue through a link
- More than one outside calendar per company
- Billing, single sign-on and a "forgot password" email
- Database changes between versions beyond new columns, which are added at the start
- Rate limits shared between several server processes

What visitors write is sent to the model provider you choose. Contacts can be erased with everything they wrote, by hand or after a set number of days.

MIT licence.
