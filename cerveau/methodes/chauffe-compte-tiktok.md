# Warming up a new TikTok account

> RULE: open TikTok by tapping its icon, type with the real keyboard (no pasting), human pace.
> Captcha → stop and tell the user. Brief for the sub-agent: `prompts/telephones.md`.

Goal: let TikTok understand the account's niche before the first posts, by behaving like a normal
person. TikTok never warns you, so do not wait for a warning.

1. Search for channels in the target niche and language.
2. Follow 10 to 20 channels, spread out over time.
3. On only some of the followed channels (e.g. 3 to 5 out of 10, never all), open the profile,
   scroll a little and watch ~10 videos while simulating boredom: the first ones fully, then half,
   then less and less.
4. Back in "For You", like videos from those channels when they show up, and scroll normally.
5. Irregular scrolling, variable durations. About 1 time in 100, go back up one video as if you
   missed something.
6. Sometimes start a swipe at ~75 % and let it snap back (hesitation).
7. ABSOLUTE RULE: never 100 % or 0 % of anything (profiles visited, likes, videos watched fully…).
   Always partial and variable.
8. To get a "For You" feed in the target language: when a video in another language shows up,
   long press → "Not interested" (not every time).
9. No comments, shares, DMs or settings changes. Act only on the target account.

Typical duration: about 1 hour per session.
Tools: `outils/tel/humain.py` (`scroll N` already applies most of these rules).

## Pitfalls
- Do not like by tapping a fixed spot: the "+" of the avatar can follow the channel. Double-tap
  the centre, or find the heart on the screenshot.
- Never double-tap an ad (it opens a website).
- A swipe that is too slow becomes a long press (share menu).
- iPhone: `wda.py tap` takes POINTS, not screenshot pixels (÷ 2 on a 2x screen).
