<!-- GENERATED FILE - do not hand-edit. Regenerate with: uv run python scripts/generate_command_docs.py -->

# /clash

League of Legends Clash.

League of Legends Clash. Members link the Riot accounts they play on, and a server's admins set up which parts of Clash the server uses.

## Setup

Members link their accounts on the dashboard's Riot accounts page, through the Riot connection on their Discord profile or with a profile icon. With a profile icon, the bot checks the account itself: five times over about six minutes, each wait twice the last, then every two minutes until the 15-minute challenge expires, because Riot takes a few minutes to show a new icon. The page updates once the bot sees it. Just before Clash, a bot owner can run /clash trust with a number of hours: until then a typed Riot ID links at once, with no icon, and the account is marked Trusted Riot ID so it can be found later. /clash trust with 0 hours ends it. The bot needs a dashboard address set to link to. Once an account is linked, the bot tells the member which one, as a reply to their /clash link when they ran it in the last 14 minutes; the bot never DMs, so otherwise only the dashboard shows it. A member who may manage the server opens the settings panel with /clash setup. With the schedule turned on and a Clash channel set, the bot reads Riot's Clash schedule for the servers its members' linked accounts play on, once a day per server and within 15 minutes of a member linking a new one, and posts each Clash in that channel. For each Clash day it makes a Discord event; it needs the Create Events permission for that, and Send Messages in the Clash channel. /clash schedule lists the Clashes the bot knows, and an organiser skips one there. With registration turned on, the bot posts one board per Clash in the Clash channel, checking every 15 minutes. A captain presses Enter a team under a day and picks one of their lasting teams. Every listed member presses Confirm, choosing the linked account they play on, or Decline; they can't confirm without an account in the Clash's region. Members who haven't answered by the confirmation deadline count as declined, which opens their spot. Leave takes a member out of a day. A member without a team presses Join the pool and picks the account they play on, which has to be in the Clash's region. With the automatic placement, the draw runs at the confirmation deadline. It fills the open spots of teams that captains entered, then makes new teams of five from the pool, placing the member who sat out the most Clash weeks first. Members left over are on the bench, which the board shows. The placement rules panel setting switches off keeping a captain's team together, the bench-first order, and two tie-breaks. Among members benched equally long, the draw prefers those who won more of the games they played together, and then those whose official Riot rank is close to their team's. With Organiser approves, the draw only proposes a placement and the board gets a Review placement button. Organisers open it to swap members and approve; nobody else can. With Captains pick, a captain with an open spot presses Pick a player and takes a member from the pool until the day starts. With tracking turned on, the bot asks Riot every 10 minutes (at most 60 accounts a round) which Clash team each linked member is on. Members on the Riot team of the day get an in the client mark on the board. A Riot team made in the client first gets an entry when two or more of its members are linked guild members, or one of them joined the pool. An hour before lock-in the bot posts one reminder naming the captains of teams that are ready (five on the Riot team) and those that are short. Once a day has started, the bot reads the Clash games of the confirmed players from Riot and rebuilds each Riot bracket as a tournament the bot organises, with the guild's team and its opponents; a team that lost plays the consolation bracket, which is its own tournament. The bot keeps the opponents' team name and tier, but no player of theirs. These brackets are Riot's, so the tournament commands can't start or change them. When the day is over, the board lists how each team fared. Every few hours the bot also reads the latest Clash, Ranked 5s, Flex and Solo/Duo games of linked members, and counts for each pair of members the games they won and lost on one side. It keeps only those counts per queue, never a match, account or time. Members turn this off on the Riot accounts page; deleting the counts on Your data doesn't stop it. When Riot forwards its users' deletion requests as a list of account identifiers, a bot owner pastes the list on the dashboard's Riot deletion requests page. The bot then purges each matching linked account and the rank and pair results collected for its member, and logs how many matched but never the identifiers.

## Commands

- [`/clash link`](#link): Link your Riot account on the dashboard
- [`/clash schedule`](#schedule): List the Clashes the bot knows; organisers can skip one
- [`/clash setup`](#setup): Open the Clash settings panel
- [`/clash trust`](#trust): Link typed Riot IDs without an icon, for some hours (bot owners only)

## /clash link {#link}

Link your Riot account on the dashboard.

It takes no options.

**Who can run it:** Anyone, in a server or in DMs.

!!! example "Example"
    You type `/clash link`.

    The bot answers with a message; only you see it:

    > A card, headed **Link your Riot account**:
    > Linking allows Winter Dragon to collect the account's Clash and ranked data; to opt out, unlink it or delete the data on Your data (a link to the dashboard's Your data page).
    > [Link a Riot account] (a button that opens the dashboard's Riot accounts page)

## /clash schedule {#schedule}

List the Clashes the bot knows; organisers can skip one.

It takes no options.

**Who can run it:** Anyone in a server; members who may manage the server, or hold the Clash organiser role, can skip a Clash.

!!! example "Example"
    You type `/clash schedule`.

    The bot answers with a card with buttons; only you see it:

    > A card listing the season's Clashes the bot knows. A Clash that is over has a filled mark, the one on now a ringed mark, and each one to come an empty mark, with its days and when they start. An organiser gets a Skip button beside each Clash to come; skipping one deletes its post and events and keeps the bot from making them, and a Restore button brings them back.

## /clash setup {#setup}

Open the Clash settings panel.

It takes no options.

**Who can run it:** Members who may manage the server, in a server.

!!! example "Example"
    You type `/clash setup`.

    The bot answers with a card with buttons; only you see it:

    > A settings card with a section per setting and a button to change it: the schedule, registration and tracking toggles, the Clash channel, the organiser and ping roles, how members are placed, the confirmation deadline, timestamps, and the naming pattern and banner. Each change shows on the card at once.

## /clash trust {#trust}

Link typed Riot IDs without an icon, for some hours (bot owners only).

| Option | Type | Required | What it is |
| --- | --- | --- | --- |
| `hours` | whole number | yes | Hours to trust typed Riot IDs; 0 ends it now (0 to 72) |

**Who can run it:** The bot's owners.

!!! example "Example"
    You type `/clash trust hours:6`.

    The bot answers with a message; only you see it:

    > A card, headed **Riot ID trust**:
    > Typed Riot IDs link at once, with no profile icon, until Saturday 19 December 2026 20:00 (in 6 hours).
    > With hours:0 the card says: Typed Riot IDs need a profile icon again.
