"""Safety rules shared by every connector: what counts as risky, what must never be typed."""

from __future__ import annotations

import re

RISKY_WORDS = re.compile(
    r"\b(send|delete|remove|erase|pay|buy|purchase|checkout|order|submit|post|publish|"
    r"install|uninstall|format|transfer|confirm|sign ?out|log ?out|shut ?down|restart|"
    r"empty recycle|permanently)\b",
    re.I,
)

# Fields an agent must never fill in, whatever it is asked.
SECRET_FIELD = re.compile(r"pass(word|code|phrase)|\bpin\b(?! ?code)|\botp\b|cvv|cvc|card ?number|cc-|"
                          r"secret|api ?key|token", re.I)
# "Search by mobile, name, card number" finds a customer (a membership card); it takes no payment card.
LOOKUP = re.compile(r"\b(mobile|phone)\b", re.I)
CARD_NUMBER = re.compile(r"card ?number", re.I)


# On a page nobody has described to us, any button that sounds like it changes data asks first.
CHANGES = re.compile(
    r"\b(save|create|add|update|approve|reject|void|refund|archive|merge|assign|import|invite|"
    r"(de)?activate|disable|block|unblock|revoke|reset|mark as|duplicate|publish|book|return|"
    r"cancel(?= \w))\b|हटा|मिटा|रद्द|सहेज|जमा|भेज|જમા|કાઢી|રદ|સાચવ|મોકલ", re.I)
LOOKS_UP = re.compile(r"\b(search|find|filters?|look ?up)\b|खोज|શોધ", re.I)


def changes_data(label: str) -> bool:
    return bool(CHANGES.search(label or "")) and not looks_things_up(label)


def looks_things_up(label: str) -> bool:
    return bool(LOOKS_UP.search(label or ""))


# What still needs a yes: what can't be taken back, what others will see, and account security.
# Ordinary typing, saving, adding and updating do not.
SENSITIVE = re.compile(
    r"\b(delete|remove|erase|discard|void|send|post|publish|submit|share|reply|connect|invite|withdraw|accept|"
    r"approve|reject|decline|cancel(?= \w)|(de)?activate|disable|block|unblock|revoke|reset|sign ?out|log ?out|"
    r"unsubscribe|unfollow|uninstall|format|shut ?down|restart|permanently|empty recycle|transfer|confirm|"
    r"order|buy|pay|purchase|checkout|install|easy apply|apply now|password|passcode|two.factor|2fa|security|privacy)\b"
    r"|हटा|मिटा|रद्द|भेज|કાઢી|રદ|મોકલ", re.I)
# A form's own button that says nothing about what it does.
VAGUE = re.compile(r"^\s*(ok|okay|yes|continue|proceed|done|go ahead)\s*$", re.I)


def needs_yes(label: str) -> bool:
    """A button or switch the person is asked about before it is used."""
    return bool(SENSITIVE.search(_words(label))) and not looks_things_up(label)


# Moving money or trading never runs by voice: the person finishes that step by hand.
# Names of actions and tasks (ids and titles; camelCase and snake_case are split into words).
MONEY_ACTION = re.compile(
    r"\b(pay|pays|paying|paid ?out|pay ?now|payouts?|(make|process|initiate|collect|record|receive|post|add|create|new|"
    r"take|capture|approve|release) payments?|checkout|check ?out|buy|sell|invest|"
    r"redeem|withdraw|withdrawals?|deposit|top ?up|recharge|refunds?|settle|settlement|"
    r"square ?off|ipo|neft|rtgs|imps|upi|remit|disburse|"
    r"place (an? )?order|(market|limit|stop) order|(cancel|modify|amend) (an? |the |my )?orders?|add (money|funds)|"
    r"(fund|funds|money|bank|wire) transfer|transfer (fund|funds|money|amount|payment))\b", re.I)
# Labels of buttons: narrower, so that tabs such as "Payments" and "Orders" still open.
MONEY_BUTTON = re.compile(
    r"\b(pay|pay ?now|make payment|confirm payment|checkout|check ?out|buy|buy ?now|sell|sell ?now|"
    r"invest|redeem|withdraw|top ?up|recharge|refund|settle|square ?off|place (an? )?order|(cancel|modify|amend) (an? |the |my |this )?order|"
    r"add (money|funds)|transfer (fund|funds|money))\b", re.I)

BLOCKED_SAY = ("I can't make payments, transfers or trades by voice. "
               "Please do that step yourself on screen.")


def _words(text: str) -> str:
    return re.sub(r"[_\-.]+", " ", re.sub(r"([a-z0-9])([A-Z])", r"\1 \2", text or ""))


def is_money_action(*names: str) -> bool:
    """An action or task that moves money or trades, judging by its id and title."""
    return any(MONEY_ACTION.search(_words(n)) for n in names if n)


def is_money_button(label: str) -> bool:
    return bool(MONEY_BUTTON.search(_words(label)))


def is_risky(label: str) -> bool:
    """A button or action whose name suggests it can't be undone (send, delete, pay...)."""
    return bool(RISKY_WORDS.search(label or ""))


def is_secret_field(*descriptions: str) -> bool:
    """A field for passwords, card numbers, one-time codes and similar."""
    def plain(d: str) -> str:                    # "user_pin", "apiKey" -> words
        return re.sub(r"[_\-.]+", " ", re.sub(r"([a-z0-9])([A-Z])", r"\1 \2", d))
    def secret(d: str) -> bool:
        if LOOKUP.search(d):
            d = CARD_NUMBER.sub("", d)
        return bool(SECRET_FIELD.search(d))
    return any(secret(d) or secret(plain(d)) for d in descriptions if d)
