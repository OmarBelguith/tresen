"""Messages where a mistake would hurt are written here, not by the model: confirmations, cancellations and handovers."""

from __future__ import annotations

from datetime import date, datetime

_DAYS = {"en": ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"],
         "de": ["Montag", "Dienstag", "Mittwoch", "Donnerstag", "Freitag", "Samstag", "Sonntag"],
         "fr": ["lundi", "mardi", "mercredi", "jeudi", "vendredi", "samedi", "dimanche"]}
_MONTHS = {"en": "January February March April May June July August September October November December".split(),
           "de": "Januar Februar März April Mai Juni Juli August September Oktober November Dezember".split(),
           "fr": "janvier février mars avril mai juin juillet août septembre octobre novembre décembre".split()}
_TEXTS = {
    "booked": {
        "en": "You're booked: {service} on {when}. If you need to change it, just write here.",
        "de": "Ihr Termin steht: {service} am {when}. Wenn Sie etwas ändern möchten, schreiben Sie einfach hier.",
        "fr": "C'est réservé : {service} le {when}. Pour changer quelque chose, écrivez simplement ici."},
    "moved": {
        "en": "Done, I moved your appointment: {service} is now on {when}.",
        "de": "Erledigt, Ihr Termin ist verschoben: {service} ist jetzt am {when}.",
        "fr": "C'est fait, votre rendez-vous est déplacé : {service} est maintenant le {when}."},
    "cancelled": {
        "en": "Your appointment is cancelled: {service} on {when}.",
        "de": "Ihr Termin ist abgesagt: {service} am {when}.",
        "fr": "Votre rendez-vous est annulé : {service} le {when}."},
    "handover": {
        "en": "I'd rather have a colleague answer that. I've passed your message on, and they will get back to you.",
        "de": "Das beantwortet am besten eine Kollegin oder ein Kollege. Ich habe Ihre Nachricht weitergegeben, jemand meldet sich bei Ihnen.",
        "fr": "Je préfère qu'un collègue vous réponde. J'ai transmis votre message, quelqu'un reviendra vers vous."},
    "not_booked": {
        "en": "{service} is not booked yet. If you'd like that too, just tell me.",
        "de": "{service} ist noch nicht gebucht. Wenn Sie das auch möchten, schreiben Sie es einfach hier.",
        "fr": "{service} n'est pas encore réservé. Si vous le souhaitez aussi, dites-le-moi ici."},
    "handover_rest": {
        "en": "A colleague will answer the rest. I've passed your message on, and they will get back to you.",
        "de": "Den Rest beantwortet eine Kollegin oder ein Kollege. Ich habe Ihre Nachricht weitergegeben, jemand meldet sich bei Ihnen.",
        "fr": "Un collègue répondra au reste. J'ai transmis votre message, quelqu'un reviendra vers vous."},
    "leave_contact": {
        "en": " Please leave an email address or phone number here so they can reach you.",
        "de": " Hinterlassen Sie hier bitte eine E-Mail-Adresse oder Telefonnummer, damit wir Sie erreichen.",
        "fr": " Laissez ici une adresse e-mail ou un numéro de téléphone pour que nous puissions vous joindre."},
    "by_ai": {
        "en": "This message was written by an AI assistant.",
        "de": "Diese Nachricht hat ein KI-Assistent geschrieben.",
        "fr": "Ce message a été rédigé par un assistant IA."},
    "i_am_ai": {
        "en": "I'm an AI assistant for {company}, not a person. If you'd rather have a colleague answer, write \"human\" and I'll pass your message on.",
        "de": "Ich bin ein KI-Assistent von {company}, kein Mensch. Wenn Ihnen lieber jemand aus dem Team antworten soll, schreiben Sie „Mitarbeiter“, dann gebe ich Ihre Nachricht weiter.",
        "fr": "Je suis un assistant IA de {company}, pas une personne. Si vous préférez qu'un collègue vous réponde, écrivez « conseiller » et je transmettrai votre message."},
    # What is said on a call, where nobody can write or click.
    "greeting": {
        "en": "Hello, this is the AI assistant of {company}. This call is recorded. How can I help?",
        "de": "Guten Tag, hier ist der KI-Assistent von {company}. Dieses Gespräch wird aufgezeichnet. Was kann ich für Sie tun?",
        "fr": "Bonjour, ici l'assistant IA de {company}. Cet appel est enregistré. Comment puis-je vous aider ?"},
    "booked_call": {
        "en": "You're booked: {service} on {when}. If you need to change it, just tell me.",
        "de": "Ihr Termin steht: {service} am {when}. Wenn Sie etwas ändern möchten, sagen Sie es mir einfach.",
        "fr": "C'est réservé : {service} le {when}. Pour changer quelque chose, dites-le-moi."},
    "not_booked_call": {
        "en": "{service} is not booked yet. If you'd like that too, just tell me.",
        "de": "{service} ist noch nicht gebucht. Wenn Sie das auch möchten, sagen Sie es mir einfach.",
        "fr": "{service} n'est pas encore réservé. Si vous le souhaitez aussi, dites-le-moi."},
    "leave_contact_call": {
        "en": " Which phone number can they reach you on?",
        "de": " Unter welcher Telefonnummer erreichen wir Sie?",
        "fr": " À quel numéro de téléphone pouvons-nous vous joindre ?"},
    "i_am_ai_call": {
        "en": "I'm an AI assistant for {company}, not a person. If you'd rather have a colleague answer, say \"human\" and I'll pass your message on.",
        "de": "Ich bin ein KI-Assistent von {company}, kein Mensch. Wenn Ihnen lieber jemand aus dem Team antworten soll, sagen Sie „Mitarbeiter“, dann gebe ich Ihre Nachricht weiter.",
        "fr": "Je suis un assistant IA de {company}, pas une personne. Si vous préférez qu'un collègue vous réponde, dites « conseiller » et je transmettrai votre message."},
    "noted_call": {
        "en": "Thank you. I've noted that for my colleagues.",
        "de": "Danke. Das habe ich für das Team notiert.",
        "fr": "Merci. Je l'ai noté pour mes collègues."},
    "still_there_call": {"en": "Are you still there?", "de": "Sind Sie noch da?", "fr": "Êtes-vous toujours là ?"},
    "hold_on_call": {"en": "I'm still checking.", "de": "Ich schaue noch nach.", "fr": "Je vérifie encore."},
    "sorry_call": {
        "en": "I'm sorry, I can't answer right now. Please try again in a moment.",
        "de": "Entschuldigung, ich kann gerade nicht antworten. Bitte versuchen Sie es gleich noch einmal.",
        "fr": "Désolé, je ne peux pas répondre pour le moment. Veuillez réessayer dans un instant."},
    "demo_busy_call": {
        "en": "The AI of this free demo is busy right now. Please ask me again in a minute.",
        "de": "Die KI dieser kostenlosen Demo ist gerade ausgelastet. Bitte fragen Sie mich in einer Minute noch einmal."},
    "demo_busy": {
        "en": "The AI of this free demo is busy right now. Please try again in a minute, or pick one of the questions below. They always work.",
        "de": "Die KI dieser kostenlosen Demo ist gerade ausgelastet. Bitte versuchen Sie es in einer Minute noch einmal oder wählen Sie unten eine Frage. Die gehen immer."},
    "summary_subject": {
        "en": "{company} today. Waiting for you: {waiting}. Appointments: {today}",
        "de": "{company} heute. Warten auf Sie: {waiting}. Termine: {today}",
        "fr": "{company} aujourd'hui. En attente : {waiting}. Rendez-vous : {today}"},
    "summary_hello": {"en": "Good morning,", "de": "Guten Morgen,", "fr": "Bonjour,"},
    "summary_waiting": {"en": "Waiting for your answer", "de": "Warten auf Ihre Antwort", "fr": "Attendent votre réponse"},
    "summary_today": {"en": "Today's appointments", "de": "Termine heute", "fr": "Rendez-vous d'aujourd'hui"},
    "summary_learn": {
        "en": "Your team answered these. You could teach the agent",
        "de": "Das hat Ihr Team beantwortet. Sie könnten es dem Assistenten beibringen",
        "fr": "Votre équipe y a répondu. Vous pourriez l'apprendre à l'assistant"},
    "summary_more": {"en": "and {n} more", "de": "und {n} weitere", "fr": "et {n} de plus"},
    "summary_visitor": {"en": "Someone without a name", "de": "Jemand ohne Namen", "fr": "Une personne sans nom"},
    "summary_off": {
        "en": "You can change the time of this email or switch it off under Front desk, Limits.",
        "de": "Uhrzeit ändern oder abschalten können Sie in den Einstellungen unter Grenzen.",
        "fr": "Vous pouvez changer l'heure de cet e-mail ou le désactiver dans Front desk, Limits."},
    "followup": {
        "en": "Hello {name},\n\nyou wrote to {company} recently. Is there anything we can still help with? You can continue here:\n{link}\n\n"
              "This is the only reminder we send.",
        "de": "Guten Tag {name},\n\nSie haben {company} vor Kurzem geschrieben. Können wir noch etwas für Sie tun? Hier geht es weiter:\n{link}\n\n"
              "Das ist die einzige Erinnerung, die wir schicken.",
        "fr": "Bonjour {name},\n\nvous avez écrit récemment à {company}. Pouvons-nous encore vous aider ? Vous pouvez continuer ici :\n{link}\n\n"
              "C'est le seul rappel que nous envoyons."},
}


def american(zone: str) -> bool:
    """English there means 2:00 PM and January 6."""
    return zone.startswith(("America/", "US/")) or zone == "Pacific/Honolulu"


def clock(at: datetime) -> str:
    return f"{(at.hour - 1) % 12 + 1}:{at:%M} {'AM' if at.hour < 12 else 'PM'}" if american(str(at.tzinfo)) else f"{at:%H:%M}"


def day_and_month(day: date, language: str, us: bool) -> str:
    lang = language if language in _MONTHS else "en"
    month = _MONTHS[lang][day.month - 1]
    return f"{month} {day.day}" if lang == "en" and us else f"{day.day}{'.' if lang == 'de' else ''} {month}"


def when(at: datetime, language: str) -> str:
    """`at` is in the company's time zone."""
    lang = language if language in _DAYS else "en"
    if lang == "en" and american(str(at.tzinfo)):
        return f"{_DAYS['en'][at.weekday()]}, {_MONTHS['en'][at.month - 1]} {at.day} at {clock(at)}"
    return f"{_DAYS[lang][at.weekday()]}{',' if lang == 'de' else ''} {at.day}{'.' if lang == 'de' else ''} {_MONTHS[lang][at.month - 1]}, {at:%H:%M}"


def text(kind: str, language: str, call: bool = False, **values) -> str:
    """`call` picks the wording for speech where there is one."""
    versions = _TEXTS.get(kind + "_call" if call else kind) or _TEXTS[kind]
    return versions.get(language, versions["en"]).format(**values).replace(" ,", ",")


def is_busy_note(words: str) -> bool:
    return words in _TEXTS["demo_busy"].values() or words in _TEXTS["demo_busy_call"].values()
