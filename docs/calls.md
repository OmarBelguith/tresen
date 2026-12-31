# Calls through ElevenLabs

People can then talk to the front desk in their browser. ElevenLabs listens and speaks. Tresen decides what is said, with the same facts, calendar and checks as in the chat, and the conversation appears in your inbox.

This is new. It has been tested with the real ElevenLabs service, but with few calls so far. There is no phone number: calls start on a page.

## Set it up

You need an ElevenLabs account and Tresen on a public address with HTTPS. Their free plan had 15 call minutes a month on 31 December 2026, and does not allow commercial use.

1. Make a password: `openssl rand -hex 24`. Put it into `.env` as `TRESEN_VOICE_KEY`.
2. At ElevenLabs, create an API key with the permission *ElevenAgents: Write*. It can expire after 15 minutes.
3. Run `python3 scripts/voice_agent.py https://desk.example.com`. It asks for the API key and the password, and creates the voice agent: calls of at most 3 minutes, one at a time, 5 a day, only from your address. `--help` shows how to change that. Afterwards you can delete the API key.
4. Put the id it prints into `.env` as `TRESEN_VOICE_AGENT`, and run `docker compose up -d`.
5. Open `https://desk.example.com/call/your-company`, or just `/call` when you are signed in. On a server with public demos, `/call` opens a demo first.

To keep strangers from using up your minutes, set `TRESEN_VOICE_CODE` as well. Calls then only start from `/call/your-company#the-code` or `/call#the-code`.

## How it behaves

- **The notice comes first.** The page says that an AI answers and that the call is recorded and shared with ElevenLabs and its model providers. ElevenLabs requires this. The greeting says it again.
- **Every sentence is checked** before it is spoken, so a caller waits for the whole answer. After two seconds the voice says "One moment, please", and after nine "I'm still checking". To shorten the wait, the free times of the days in question are read before the model is asked, and models that always think are told to think little. `TRESEN_CALL_MODEL` sets a faster model for calls only, with `TRESEN_MODEL` as its backup.
- **A sentence that arrives twice** is answered once, and books once. ElevenLabs sends a sentence again when the caller interrupts or goes on talking.
- **For a booking it asks for a phone number**, because spoken email addresses are often misheard. Check names and numbers in the inbox.
- **In draft mode** nothing is said that you have not approved: the caller hears that the message was noted.
- **After a handover** the caller can still leave a number. Nobody joins the call.
