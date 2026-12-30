# Before real customers write to it

A list for the first real company. It is not legal advice.

## The server

1. Rent a server in the EU with Docker, and point a domain at it, for example `desk.example.com`.
2. Run `scripts/setup.sh`. In `.env`, set `TRESEN_URL=https://desk.example.com`, `TRESEN_DOMAIN=desk.example.com`, the model and the mail server.
3. Keep a copy of `TRESEN_BACKUP_PASSWORD` somewhere else. Without it the backups cannot be opened.
4. `docker compose --profile https up -d --build` starts everything. Caddy gets the certificate by itself.

Only ports 80 and 443 should be open. Leave out `--profile https` if you already have a proxy for HTTPS.

## The model

Everything a visitor writes goes to the model provider. Choose one that signs a data processing agreement, works in the EU and does not train on your data. For Mistral directly:

```sh
TRESEN_MODEL_URL=https://api.mistral.ai/v1
TRESEN_MODEL=mistral-5-flash
```

Mistral hosts data in the EU by default. Switch off training in its admin panel. This direct connection has not been tried yet: the evals ran through OpenRouter.

## In Tresen, on the *Front desk* page

- **Agent: Draft.** Your team approves every answer. *Off* stops the AI at once, and messages go to your team.
- **Language of the chat window.** The notice that an AI answers is shown in this language and cannot be removed. Reasons for a handover are then written in this language too. Each teammate picks English or German for the dashboard in their own menu; it starts in the language of their browser.
- **Link to your privacy policy.** Shown at the top of the chat.
- **Erase people after.** For example 30 days after their last message or appointment. This cannot be undone.

One person can be erased at any time on the *Contacts* page. Erased people stay in the backups until those are deleted, after 14 days by default (`TRESEN_BACKUP_DAYS`).

## Backups

An encrypted copy is saved in `./backups` every day.

```sh
docker compose run --rm backup now
docker compose run --rm backup check FILE     # restores it into a spare database and counts what is in it
docker compose stop app && docker compose run --rm backup restore FILE && docker compose start app
```

Copy the files to a second place: a backup on the same server is lost together with it. A failed backup only shows in `docker compose logs backup`.

## Passwords

People change their own on the *Front desk* page, and an owner can give staff a new one or remove them. An owner who is locked out:

```sh
docker compose exec app python -m tresen.reset_password mara@example.com
```

## What is stored

| What | Why | Until |
| --- | --- | --- |
| Name, email, phone, notes | to answer and to book | erased by hand or after the set days |
| Messages and appointments | the same | the same |
| Emails sent | to show what went out | the same |
| Staff names, emails, password hashes | to sign in | removed by the owner |
| A key in the visitor's browser | to show their own chat again | they clear it |

If you connect [Google Calendar](google-calendar.md) or [Outlook](outlook-calendar.md), Google or Microsoft receives the service, the time, and the name, phone and email of each customer with an appointment.

The model provider receives the chat, the name, email and phone of that contact, their appointments, and the company's facts.

## A paragraph for a German privacy policy

A draft. Fill in the brackets and have it checked.

> **Chat auf unserer Website.** Wenn Sie uns über den Chat schreiben, verarbeiten wir Ihre Nachrichten, Ihre Kontaktdaten und Ihre Termine, um Ihre Anfrage zu beantworten und Termine zu vereinbaren. Antworten werden von einer KI vorbereitet [und vor dem Versand von unserem Team geprüft]. Dafür setzen wir als Auftragsverarbeiter [Betreiber des Servers] und [Anbieter des KI-Modells] ein. Wir löschen die Daten [30] Tage nach Ihrer letzten Nachricht oder Ihrem letzten Termin, in Sicherungskopien spätestens [14] Tage danach. Damit Sie den Chat später fortsetzen können, speichert Ihr Browser einen Schlüssel. Bitte schreiben Sie keine sensiblen Daten in den Chat.
