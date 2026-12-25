"""Frozen test set: 45 announcements, 15 each with the deadline as 1st, 2nd and 3rd date.

Written by the same AI that wrote the agent and the keyword rules, after it had seen
results on the earlier, retired test set. Frozen (hash in evidence/test_freeze.txt)
before any version was run on it. (text, position of the true submission deadline)
"""

FIRST = [
 "Abstracts are due 4 February 2027. Reviews go out 18 March 2027.",
 "Get your entry in by March 12, 2027. The jury meets April 2, 2027. Winners appear on April 20, 2027.",
 "The portal locks on 7 April 2027 at 17:00 UTC. Judging starts 9 April 2027.",
 "Deadline: May 14, 2027. Finalists announced June 1, 2027. Gala: July 3, 2027.",
 "You have until 22 May 2027 to hand in your manuscript. We reply to authors on 30 August 2027.",
 "We accept applications through June 6, 2027 at 11:59 PM PT. Interviews take place June 21, 2027.",
 "Nominations close on 11 June 2027. The ballot opens on 25 June 2027. The ceremony is on 16 July 2027.",
 "Please return the signed form before 3 July 2027. Term begins 19 July 2027.",
 "July 28, 2027 is the cutoff for photo uploads. Public voting begins August 2, 2027.",
 "Last day to register your team: 9 August 2027. Hack day: 21 August 2027.",
 "Pitches must reach us by 15 August 2027. The panel convenes on 1 September 2027. Offers are made on 10 September 2027.",
 "Ticket holders can send questions up to September 5, 2027. The webinar airs on September 12, 2027.",
 "Submit your recipe no later than 1 October 2027. The cookbook prints on 15 January 2028.",
 "Bids will not be accepted after 13 October 2027 at 2 PM EDT. Bids are opened on 14 October 2027.",
 "Entries end November 8, 2027. Results: December 3, 2027.",
]

SECOND = [
 "The contest opened on 1 February 2027. All entries are due by 26 February 2027.",
 "Briefing session: March 2, 2027. Proposals must be lodged by March 30, 2027 at 5 PM AEDT. Award notice: May 4, 2027.",
 "Join us from 5 April 2027. Uploads stop on 25 April 2027. Prizes are posted on 10 May 2027.",
 "Winners will be revealed on August 9, 2027. The closing date is July 9, 2027.",
 "The theme drops on 14 May 2027 at 12:00 UTC. Games must be uploaded by 17 May 2027 at 12:00 UTC.",
 "Applications open June 1, 2027. Applications close June 29, 2027. Decisions are sent July 30, 2027.",
 "Early feedback is offered until 8 June 2027. The final deadline is 22 June 2027. The showcase is on 6 July 2027.",
 "Our summer fair is on 17 July 2027. Stallholders need to book by 1 July 2027.",
 "Round one began 2 August 2027. Your finished essay has to arrive before 31 August 2027.",
 "The survey launched September 1, 2027 and stays open until September 21, 2027. A report follows on October 30, 2027.",
 "Rules were published on 10 September 2027. We stop taking submissions on 10 October 2027. Judging closes 25 October 2027.",
 "Q&A webinar on 4 October 2027. Send your film by 18 October 2027 at 23:59 CET. Screening on 20 November 2027.",
 "The library is shut on 12 November 2027. Return competition entries to the desk by 19 November 2027.",
 "Voting ends December 20, 2027. To be included, post your project by December 6, 2027.",
 "Orientation is 3 January 2028. Coursework is due 28 January 2028. Grades are released 18 February 2028.",
]

THIRD = [
 "The challenge was announced on 4 January 2027. Building starts 11 January 2027. Entries close 8 February 2027.",
 "Winners: April 30, 2027. Kickoff: March 1, 2027. Submit by: March 31, 2027.",
 "Registration closes 2 April 2027. The sprint starts 9 April 2027. Final demos must be uploaded by 11 April 2027.",
 "Mentors are assigned on 3 May 2027. Midpoint check-in is 17 May 2027. The last chance to submit is 31 May 2027 at 6 PM EST.",
 "Sign-ups end June 4, 2027. Topics are released June 7, 2027. Papers are due June 28, 2027.",
 "The fund opens 1 July 2027. A drop-in clinic runs 8 July 2027. Forms must be received by 29 July 2027. Payments start 1 September 2027.",
 "We will announce the shortlist on 20 August 2027 and winners on 3 September 2027. Entry is possible up to 6 August 2027.",
 "Volunteers meet on 14 August 2027. The park is cleaned on 28 August 2027. Photo contest entries close 4 September 2027.",
 "Season one ended 30 August 2027. Season two starts 6 September 2027. Lock in your roster before 13 September 2027.",
 "Call for talks published: 7 September 2027. Speaker office hours: 14 September 2027. Talk submissions end: 5 October 2027.",
 "The prize was founded on 2 October 2027. This year's window opens 1 November 2027 and shuts 30 November 2027.",
 "Beta access begins 4 October 2027. Public launch is 1 November 2027. Bug bounty reports are accepted until 15 November 2027.",
 "Judges are named on 8 November 2027. Practice round: 15 November 2027. Official entries must be in by 22 November 2027 at 9 AM GMT.",
 "Drafts can be shared for comment on 1 December 2027. Comments come back 8 December 2027. Hand in the final version on 15 December 2027.",
 "Doors open 10 January 2028. The exhibition runs to 30 January 2028. Artists, deliver your works by 20 December 2027.",
]

# Interleaved so the order in the file carries no pattern.
TEST = [case for trio in zip(((t, 1) for t in FIRST), ((t, 2) for t in SECOND), ((t, 3) for t in THIRD))
        for case in trio]
