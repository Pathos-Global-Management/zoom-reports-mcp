# Set up the Zoom app

This guide is for a Zoom account admin. You do this once. Afterwards, people who use the reports only need the Account ID, Client ID and Client Secret.

You need a Zoom plan that includes reporting: **Business**, **Business Plus** or **Enterprise**.

## 1. Create a dedicated service user

Create a Zoom user that is only used for these reports, not a person's day-to-day login.

It does not need its own mailbox, and it does not need a Zoom or email group. A plus-address alias of an existing mailbox is enough, for example `name+zoom-reports@example.com`.

## 2. Create a view-only Reports role

1. In the Zoom admin portal, create a custom role.
2. Grant only view-only Reports permissions. Do not grant meeting admin, user admin or recording admin.
3. Assign that role to the service user.

## 3. Create a Server-to-Server OAuth app

1. Sign in to the [Zoom App Marketplace](https://marketplace.zoom.us/) as the service user.
2. Create a **Server-to-Server OAuth** app. Name it so it is obvious, for example `Attendance reports (read-only)`.
3. Add scopes, as in the table below.
4. Do not add any scope that can create or change Zoom data. Some past-meeting participant scopes may not appear in the picker. That is fine. This server uses the meeting participant report, not the past-meeting participants API.
5. Activate the app.
6. Copy the Account ID, Client ID and Client Secret.

| Marketplace name | Scope | Used by |
| --- | --- | --- |
| View meeting participant reports | `report:read:list_meeting_participants:admin` | Required. Used for participant lists, attendance checks, and the summary's per-meeting check. |
| View meeting reports for a user | `report:read:user:admin` | Needed for `list_user_meetings` and `show_rate_summary`. |

The legacy scope `report:read:admin` also satisfies both report calls, if an older app already has it.

Until `report:read:user:admin` is added, participant and attendance checks still work. Listing meetings and the show-rate summary return a short missing-scope message and do not call the meetings endpoint.

## 4. Store and share the credentials

Keep the Account ID, Client ID and Client Secret in a secrets manager. Share them only through that secrets manager, never in email or chat.

Do not commit the client secret, and do not paste it into a shell profile as plain text. When someone installs the Claude Desktop extension, they type the three values into the install screen. Claude Desktop stores the client secret in the operating system keychain.

If a secret is exposed, rotate the Client Secret on the Zoom app, update it in the secrets manager, and give people the new value through the secrets manager only.

## Limits

Zoom report data only looks back **6 months**. Each user-meeting report call can cover at most **1 month**. This server splits a longer date range into calendar months, and it refuses a start date older than six months.

The user meeting report only includes meetings with **two or more** unique participants.

Report APIs have Zoom's **Heavy** rate-limit label. This server sends those calls one at a time. If Zoom returns `429`, it waits for the `Retry-After` header, or backs off, and then retries. A month of meetings can take a while on purpose.

## Troubleshooting

**Invalid client, or Zoom rejected the credentials.** The token request failed, often with `invalid_client`. Check that the Account ID, Client ID and Client Secret are complete and belong to the same Server-to-Server app. A typo, a secret that was rotated, or values from a different app will all fail. After you correct them, try again.

**Missing scope.** The tool names the scope it needs, for example `report:read:user:admin`. Add that scope on the Server-to-Server app, then run the request again so a new token is minted. An existing token will not pick up a newly added scope until it is refreshed.

**Report not found.** This is common when the meeting is more than 6 months old, or when it has no recorded participants (including meetings with fewer than two unique participants on the user meeting report). It can also happen if the meeting id is wrong, or if you used a numeric id for an older instance of a recurring meeting — those need the meeting UUID.

**Rate limiting.** If Zoom is throttling requests, wait a minute and try again. The server already retries a few times. Asking for a large date range, or many meetings at once, will be slower.
