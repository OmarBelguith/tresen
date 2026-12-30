# Connecting an Outlook calendar

Busy times in Outlook then block bookings in Tresen, and appointments made in Tresen appear in Outlook. It works with Microsoft 365 accounts for work or school, and with personal accounts such as outlook.com.

## Once per server

Microsoft wants every server to have its own registration. It is free. You need a Microsoft Entra directory, which every company with Microsoft 365 has. Without one, a free Azure account creates it; Microsoft may ask for a card to check who you are.

1. Open [App registrations](https://entra.microsoft.com/#view/Microsoft_AAD_RegisteredApps/ApplicationsListBlade) and choose *New registration*.
2. Under *Supported account types*, choose *Any Entra ID Tenant + Personal Microsoft accounts*.
3. Under *Redirect URI*, choose *Web* and enter `https://desk.example.com/api/outlook/back` (your `TRESEN_URL`, then `/api/outlook/back`).
4. Under *API permissions*, add the delegated permissions `Calendars.ReadWrite` and `offline_access` of Microsoft Graph.
5. Under *Certificates & secrets*, create a client secret and copy its *Value*. It ends on the date you choose, after two years at most, and Tresen then says so in the settings. Make a new one before that day.
6. Put the *Application (client) ID* and the secret's value into `.env` as `TRESEN_OUTLOOK_ID` and `TRESEN_OUTLOOK_SECRET`, and run `docker compose up -d`.

In other companies than your own, Microsoft may ask their administrator to allow the app, because its publisher is not verified. If you host Tresen for others, apply for Microsoft's free publisher verification.

## Once per company

An owner opens *Front desk*, then *Calendar*, and connects. Tresen uses the main calendar of that account. A company has one outside calendar: Outlook or [Google](google-calendar.md).

## How it behaves

- **Only times are read.** Titles, guests and descriptions are never requested. Entries marked *free* or *working elsewhere*, cancelled meetings and declined invitations are ignored.
- **An entry takes one place.** With two appointments at once, one entry leaves one place. An entry for the whole day that is marked *busy* closes the day.
- **It looks again before every booking.** If Microsoft does not answer, the agent still answers questions, and hands over to your team instead of offering times. Your team can still book by hand, with the times read last.
- **Change appointments in Tresen.** One that was moved or deleted in Outlook is put back within the hour, because the customer has been told the old time. A copy of it is removed.
- **What goes to Microsoft:** service, time, and the name, phone and email of the customer. Erasing a person in Tresen removes their appointments there too, as long as the calendar is connected.
- **Disconnecting** makes Tresen forget its access key. To withdraw the permission at Microsoft as well, remove the app at [myapps.microsoft.com](https://myapps.microsoft.com) (work) or [account.live.com/consent/Manage](https://account.live.com/consent/Manage) (personal).
- The access key is stored encrypted with `TRESEN_SECRET`. If you change that, connect again.
