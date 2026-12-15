<!-- GENERATED FILE - do not hand-edit. Regenerate with: uv run python scripts/generate_command_docs.py -->

# /clash

League of Legends Clash.

League of Legends Clash. Members link the Riot accounts they play on, and a server's admins set up which parts of Clash the server uses.

## Setup

Members link their accounts on the dashboard's Riot accounts page, through the Riot connection on their Discord profile or with a profile icon. With a profile icon, the bot checks the account itself: five times over about six minutes, each wait twice the last, then every two minutes until the 15-minute challenge expires, because Riot takes a few minutes to show a new icon. The page updates once the bot sees it. Just before Clash, a bot owner can run /clash trust with a number of hours: until then a typed Riot ID links at once, with no icon, and the account is marked Trusted Riot ID so it can be found later. /clash trust with 0 hours ends it. The bot needs a dashboard address set to link to. Once an account is linked, the bot tells the member which one, as a reply to their /clash link when they ran it in the last 14 minutes; the bot never DMs, so otherwise only the dashboard shows it. A member who may manage the server opens the settings panel with /clash setup. Clash posts picks what the bot posts for each Clash: nothing, its schedule, or its schedule with registration. A change applies from the next Clash; one already posted stays as it is. With Clash posts on and a Clash channel set, the bot reads Riot's Clash schedule for the servers its members' linked accounts play on, once a day per server and within 15 minutes of a member linking a new one, and posts each Clash in that channel. For each Clash day it makes a Discord event; it needs the Create Events permission for that, and Send Messages in the Clash channel. With registration, that post is the Clash's board: one message with every day, its teams and the buttons to join. The Discord events link to it. Deleting the bot's message about a Clash stops that Clash in the server: no deadline, draw or reminder runs, its Discord events are deleted, and it changes nobody's bench count. The bot also notices a message that was deleted while it was offline, within 15 minutes of starting. Repost, at the bottom of the settings panel, brings the Clash back: it sends the message again in the Clash channel with every answer so far, pings the ping role again, makes the missing Discord events and removes the earlier message if it is still there. It uses the panel's settings of that moment, so it also turns a posted schedule into one with registration. Under each day are three buttons. Join puts a member down for the day with the linked account they play on, which has to be in the Clash's region; a member with several accounts there picks one. A member of a lasting team picks that team or Any team first, and one without a team is looking for a team. Join as team is for captains: it enters their lasting team, confirms the captain and lists the other members, who press Join to confirm. Leave takes a member out of the day, and they can Join again until the confirmation deadline. Members who haven't answered by then are taken out, which opens their spot. More than five members of a team can join; the five who play are chosen at the confirmation deadline. The captain keeps a spot, the members who sat out the most Clash weeks come next, and then whoever joined first. When a captain enters a team, the bot starts a thread under the board and mentions every member there, and says who may be benched when there are more than five. Those members also get a private warning when they press Join. A captain whom five others outwaited is asked once, in the thread, whether they give up their spot; only they can press that button, and giving it up counts as sitting out. The bot needs the Create Public Threads and Send Messages in Threads permissions for this; without them it replies to the board in the channel. With the automatic placement, the draw runs at the same deadline. It fills the open spots of teams that captains entered, then makes new teams of five from everyone still looking for a team, placing the member who sat out the most Clash weeks first. The last two to four form one shorter team, and the board asks them to find more players in the client. Playing in such a team counts as sitting out, unless tracking is on and Riot's games show all its members playing together. One member left alone is on the bench, which the board shows. When someone leaves after the deadline, their spot goes to a member of that team who is on the bench, or else to whoever sat out longest. The placement rules panel setting switches off keeping a captain's team together, the bench-first order, and two tie-breaks. Among members benched equally long, the draw prefers those who won more of the games they played together, and then those whose official Riot rank is close to their team's. With Organiser approves, the draw only proposes a placement and the board gets a Review placement button. Organisers open it to swap members and approve; nobody else can. With Captains pick, a captain with an open spot presses Pick a player and takes a member from the pool until the day starts. With tracking turned on, the bot asks Riot every 10 minutes (at most 60 accounts a round) which Clash team each linked member is on. Members on the Riot team of the day get an in the client mark on the board. A Riot team made in the client first gets an entry when two or more of its members are linked guild members, or one of them joined the pool. An hour before lock-in the bot posts one reminder naming the captains of teams that are ready (five on the Riot team) and those that are short. Once a day has started, the bot reads the Clash games of the confirmed players from Riot and rebuilds each Riot bracket as a tournament the bot organises, with the guild's team and its opponents; a team that lost plays the consolation bracket, which is its own tournament. The bot keeps the opponents' team name and tier, but no player of theirs. These brackets are Riot's, so the tournament commands can't start or change them. When the day is over, the board lists how each team fared. Every few hours the bot also reads the latest Clash, Ranked 5s, Flex and Solo/Duo games of linked members, and counts for each pair of members the games they won and lost on one side. It keeps only those counts per queue, never a match, account or time. Members turn this off on the Riot accounts page; deleting the counts on Your data doesn't stop it. When Riot forwards its users' deletion requests as a list of account identifiers, a bot owner pastes the list on the dashboard's Riot deletion requests page. The bot then purges each matching linked account and the rank and pair results collected for its member, and logs how many matched but never the identifiers.

## Commands

- [`/clash link`](#link): Link your Riot account on the dashboard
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

## /clash setup {#setup}

Open the Clash settings panel.

It takes no options.

**Who can run it:** Members who may manage the server, in a server.

!!! example "Example"
    You type `/clash setup`.

    The bot answers with a card with buttons; only you see it:

    > A settings card with a section per setting and a button to change it: what the bot posts for each Clash, the tracking toggle, the Clash channel, the organiser and ping roles, how members are placed, the confirmation deadline, timestamps, and the naming pattern and banner. A Repost button sends a posted Clash's message again. Each change shows on the card at once.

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
