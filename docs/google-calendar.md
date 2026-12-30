# Connecting Google Calendar

Busy times in Google then block bookings in Tresen, and appointments made in Tresen appear in Google.

## Once per server

Google wants every server to have its own registration. It is free.

1. Create a project at [console.cloud.google.com](https://console.cloud.google.com) and enable the *Google Calendar API* in it.
2. Under *Google Auth Platform*, set up the consent screen. With Google Workspace, choose *Internal*, and you are done with this step. Otherwise choose *External* and publish the app to *production*: while it is in *testing*, Google ends every connection after 7 days.
3. Under *Data access*, add the scope `https://www.googleapis.com/auth/calendar.events.owned`.
4. Create a client of the type *Web application*, with the redirect address `https://desk.example.com/api/google/back` (your `TRESEN_URL`, then `/api/google/back`).
5. Put the two values into `.env` as `TRESEN_GOOGLE_ID` and `TRESEN_GOOGLE_SECRET`, and run `docker compose up -d`.

An external app that Google has not verified shows a warning before the consent screen, and at most 100 people can connect. That is enough for your own company. If you host Tresen for others, apply for Google's verification.

## Once per company

An owner opens *Front desk*, then *Calendar*, and connects. Tresen uses the main calendar of that Google account.

## How it behaves

- **Only times are read.** Titles, guests and descriptions are never requested. Entries marked *free*, declined invitations and working locations are ignored.
- **An entry takes one place.** With two appointments at once, one entry leaves one place. An entry for the whole day that is marked *busy* closes the day.
- **It looks again before every booking.** If Google does not answer, the agent still answers questions, and hands over to your team instead of offering times. Your team can still book by hand, with the times read last.
- **Change appointments in Tresen.** One that was moved or deleted in Google is put back within the hour, because the customer has been told the old time.
- **What goes to Google:** service, time, and the name, phone and email of the customer. Erasing a person in Tresen removes their appointments there too, as long as the calendar is connected.
- The access key is stored encrypted with `TRESEN_SECRET`. If you change that, connect again.

A company has one outside calendar: Google or [Outlook](outlook-calendar.md).
