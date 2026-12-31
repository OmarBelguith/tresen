#!/bin/sh
# Writes .env with fresh passwords. Run it once.
set -e
cd "$(dirname "$0")/.."
[ -e .env ] && { echo ".env already exists, nothing changed."; exit 0; }
random() { od -An -tx1 -N24 /dev/urandom | tr -d ' \n'; }
umask 077
cat > .env <<ENV
POSTGRES_PASSWORD=$(random)
TRESEN_DB_PASSWORD=$(random)
TRESEN_SECRET=$(random)
# opens the backups. Keep a copy somewhere else: without it they are lost
TRESEN_BACKUP_PASSWORD=$(random)
# the address people reach this server at
TRESEN_URL=http://localhost:8000
# for "docker compose --profile https up -d": the domain that points to this server, for example desk.example.com
TRESEN_DOMAIN=
# "first": one company creates its account, then sign-up closes. "open": a hosted service for many companies
TRESEN_SIGNUPS=first
# any server with an OpenAI-style chat API
TRESEN_MODEL_URL=https://openrouter.ai/api/v1
TRESEN_MODEL=anthropic/claude-haiku-5.5
TRESEN_MODEL_KEY=
# to connect Google Calendar, see docs/google-calendar.md
TRESEN_GOOGLE_ID=
TRESEN_GOOGLE_SECRET=
# to connect Outlook calendars, see docs/outlook-calendar.md
TRESEN_OUTLOOK_ID=
TRESEN_OUTLOOK_SECRET=
# for calls through ElevenLabs, see docs/calls.md
TRESEN_VOICE_AGENT=
TRESEN_VOICE_KEY=
TRESEN_VOICE_CODE=
# smtp://user:password@host:587, for confirmations and follow-ups
TRESEN_SMTP_URL=
TRESEN_MAIL_FROM=front desk <noreply@localhost>
ENV
echo "Wrote .env. Add your model key, then run: docker compose up -d --build"
