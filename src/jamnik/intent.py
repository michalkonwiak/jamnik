"""What the user wants back: an answer, a plan, a review, a change, or proof (ADR 0029).

The mode decides how much machinery a request gets. A question answered through a worktree, a
branch, and a verification pass costs more and says less than the answer alone, so the mode is
settled before anything else, by rules that call no model. The user can always pick another.

The rules read sentences, not keywords: "review the parser" asks for a review, "add a review
step" for a change. When nothing points either way the request is a change, because that is what
people send a coding agent most often, and the reason says that it was a default.
"""

from __future__ import annotations

import re

from jamnik.ir import Mode, Model


class Route(Model):
    mode: Mode
    reason: str


_VERBS_EN = (
    "add|fix|implement|create|build|make|change|update|remove|delete|rename|refactor|move|replace"
    "|write|migrate|upgrade|bump|improve|optimi[sz]e|speed up|extract|convert|support|introduce|use"
    "|set|enable|disable|handle|clean up|cleanup|style|redesign|rewrite|split|merge|wire|install"
    "|configure|document|translate|correct|adjust|reduce|increase|simplify|drop|ensure|apply|dedupe"
)
_VERBS_PL = (
    "dodaj|napraw|popraw|zmie[nń]|usu[nń]|zr[oó]b|stw[oó]rz|utw[oó]rz|zaimplementuj|przenie[sś]"
    "|wydziel|zrefaktoryzuj|refaktoryzuj|przepisz|zaktualizuj|podbij|napisz|przygotuj|ulepsz"
    "|zoptymalizuj|przy[sś]piesz|upro[sś][cć]|zamie[nń]|pod[lł][aą]cz|wdr[oó][zż]|wprowad[zź]|ustaw"
    "|w[lł][aą]cz|wy[lł][aą]cz|obs[lł]u[zż]|przet[lł]umacz|skr[oó][cć]|zmniejsz|zwi[eę]ksz|przer[oó]b"
    "|dostosuj|wyczy[sś][cć]|rozbij|po[lł][aą]cz|skonfiguruj|zainstaluj|udokumentuj|zbuduj"
)
_CHANGE = re.compile(rf"(?:{_VERBS_EN}|{_VERBS_PL})\b")
# A change asked for after a conjunction: "review the parser and fix what you find". After an
# English question word the bare verb is ambiguous ("why does it add and remove rows"), so there
# only "and fix it" counts.
_THEN_CHANGE = re.compile(
    rf"(?:,|;|:|\band\b|\bthen\b|\bi\b|\boraz\b|\bpotem\b|\bnast[eę]pnie\b|\ba\b|-)\s*"
    rf"(?:then |also |please |od razu |potem |te[zż] )?(?:{_VERBS_EN}|{_VERBS_PL})\b"
)
_THEN_FIX = re.compile(
    rf"\b(?:and|then)\s+(?:then |also |please )?(?:fix|implement|change|update|correct)\s+"
    rf"(?:it|them|that|this)\b|(?:,|\bi\b|\boraz\b|\bpotem\b)\s*(?:potem |od razu )?(?:{_VERBS_PL})\b"
)
_POLITE_CHANGE = re.compile(
    rf"(?:can|could|would|will) (?:you|we)(?: please| maybe| also)?\s+(?:{_VERBS_EN})\b"
    r"|(?:czy )?(?:mo[zż]esz|m[oó]g[lł](?:by[sś]|aby[sś])|mo[zż]emy|zechcesz)(?: prosz[eę]| te[zż])?\s+"
    r"(?:doda|napraw|popraw|zmieni|usun|zrobi|stworz|utworz|zaimplement|przenie|wydziel|refaktor"
    r"|zrefaktor|przepis|zaktualiz|podbi|napisa|ulepsz|zoptymal|przy[sś]piesz|upro[sś]ci|zamieni"
    r"|pod[lł][aą]czy|wdro[zż]y|wprowadz|ustawi|w[lł][aą]czy|wy[lł][aą]czy|obs[lł]u[zż]y)\w*"
)
_NO_CHANGE = re.compile(
    r"\b(?:don'?t|do not|without)\s+(?:chang\w+|edit\w*|modify\w*|touch\w*|writ\w+)\s+"
    r"(?:anything|any (?:files?|code)|(?:the |my )?(?:code|files))\b(?! else| other| except)"
    r"|\bno (?:code |file )?changes\b(?! to| in)|\bread[- ]only\b(?! \w*(?:mode|field|property|user))"
    r"|\bnie\s+(?:zmieniaj|modyfikuj|edytuj|ruszaj|wprowadzaj|r[oó]b)\s+"
    r"(?:niczego|nic|(?:[zż]adnych\s+)?(?:kodu|plik[oó]w|zmian))\b(?!\s+(?:innego|poza|opr[oó]cz|w\b))"
    r"|\bbez\s+(?:wprowadzania zmian|zmieniania (?:kodu|plik[oó]w)|modyfikowania|modyfikacji (?:kodu|plik)"
    r"|edytowania|edycji (?:kodu|plik)|zmian w (?:kodzie|plikach))"
    r"|\btylko (?:oce[nń]|powiedz|odpowiedz|wyja[sś]nij|przeanalizuj|sprawd[zź]|zaproponuj)\b"
    r"|\b(?:just|only) (?:tell me|explain|answer|review|assess|analy[sz]e)\b"
)
_FILLER = re.compile(
    r"^(?:(?:hej|hey|hi|cze[sś][cć]|ok|okej|okay|dobra|super|please|prosz[eę]|pls|teraz|now|then|also"
    r"|and|so|well|i(?! (?:want|need|would)\b)|a|no to|to|if so|if not|je[sś]li nie|je[sś]li tak|a je[sś]li nie to)\b[\s,:]*)+"
)

# Matched at the start of a sentence, most specific first: "plan a review of X" is a plan.
_CUES: tuple[tuple[Mode, re.Pattern[str]], ...] = (
    (
        Mode.PLAN,
        re.compile(
            r"(?:re)?plan\b(?! (?:page|card|name|type|id)\b)|zaplanuj|rozplanuj|zaprojektuj\b"
            r"|(?:make|write|prepare|create|draft|give me|propose|przygotuj|stw[oó]rz|napisz|zr[oó]b"
            r"|opracuj|daj|zaproponuj|rozpisz)\s+(?:\S+\s+){0,3}?plan(?:\s*$|[.,:;]"
            r"|\s+(?:for|of|to|how|first|jak|na|dla|wdro|migr|refak|zmian|prac|implement|dzia))"
            r"|zaproponuj (?:architektur|rozwi[aą]zan|podej[sś]ci)|propose (?:an? )?(?:approach|architecture|design)"
        ),
    ),
    (
        Mode.REVIEW,
        re.compile(
            r"review\b|code review|audit\b|critique\b|assess\b|evaluate\b|rate\b|zrecenzuj|przejrzyj"
            r"|oce[nń]\b|oceni[cć]|skrytykuj|audyt\b|zaudytuj|przeaudytuj"
            r"|(?:zr[oó]b|do|give me|przeprowad[zź]|wykonaj|run|daj)\s+(?:\S+\s+){0,3}?"
            r"(?:code review|review|audit|audyt|przegl[aą]d|recenzj[eę])\b"
        ),
    ),
    (
        Mode.VERIFY,
        re.compile(
            r"(?:run|uruchom|odpal|pu[sś][cć])\s.*\b(?:tests?|testy|test[oó]w|suite|checks?|lint\w*|typecheck)\b"
            r"|(?:verify|zweryfikuj)\s.*\b(?:changes?|work|diff|zmian\w*|prac[eęy])\b"
            r"|(?:check|see|sprawd[zź])\s*,?\s*(?:if|that|whether|czy)\s.*\b(?:tests?|testy|build|checks?|ci|lint\w*)"
            r"\s+(?:still )?(?:pass\w*|przechodz\w*|dzia[lł]a\w*|green|works?)"
        ),
    ),
    (
        Mode.INVESTIGATE,
        re.compile(
            r"investigate\b|trace\b|analy[sz]e\b|find out\b|figure out\b|look into\b|explore\b|determine\b"
            r"|find (?:the |a )?(?:root )?(?:cause|reason|source)\b|why\b|zbadaj|przeanalizuj|prze[sś]led[zź]"
            r"|znajd[zź] (?:przyczyn|[zź]r[oó]d[lł]|powod)|ustal\b|zdiagnozuj|dlaczego\b|sk[aą]d (?:si[eę] )?bierze"
            r"|(?:check|sprawd[zź])\s*,?\s*(?:if|whether|why|how|what|where|czy|dlaczego|jak|co|gdzie|sk[aą]d)\b"
        ),
    ),
    (
        Mode.ASK,
        re.compile(
            r"(?:explain|tell me|show me (?:how|where|what|why)|describe how|what|what's|which|who|how"
            r"|where|when|is|are|was|were|does|do(?! not\b)|did|should|has|have (?:we|you|i|they)"
            r"|can|could|would(?! be\b)|will|any (?:idea|thoughts))\b"
            r"|i (?:want|need|would like) to (?:know|understand)\b"
            r"|(?:czy|co|jak|jaki\w*|kt[oó]r\w*|kto|kiedy|gdzie|ile|po co|sk[aą]d|wyja[sś]nij|wyt[lł]umacz"
            r"|powiedz|opowiedz|poka[zż] (?:mi )?(?:jak|gdzie|co)|opisz (?:mi|jak|co))\b"
            r"|(?:chc[eę]|chcia[lł]\w*|potrzebuj[eę]) (?:wiedzie[cć]|zrozumie[cć]|si[eę] dowiedzie[cć])\b"
        ),
    ),
)
# "Jak klikam zapisz, to wywala błąd" and "when I save, it crashes" report a defect; they only
# start like a question.
_DEFECT = re.compile(
    r"^(?:jak|when|gdy|kiedy|co chwil[eę])\b.*(?:\bcrash|\bbroken|\bfails?\b|\berror|\bnie dzia[lł]a"
    r"|\bwywala|\bb[lł][aą]d|\bpsuje|\bznika|\bzawiesza|\bnie zapisuje)"
)

_REASONS = {
    Mode.ASK: "It asks a question.",
    Mode.INVESTIGATE: "It asks to find something out.",
    Mode.PLAN: "It asks for a plan.",
    Mode.REVIEW: "It asks for an assessment of what is there.",
    Mode.VERIFY: "It asks to run the checks.",
}
READ_ONLY = frozenset({Mode.ASK, Mode.INVESTIGATE, Mode.PLAN, Mode.REVIEW})


def _sentences(text: str) -> list[str]:
    parts = re.split(r"(?<=[.?!])\s+|\n+", text)
    return [s for p in parts if (s := _FILLER.sub("", p.strip(" \t-*•>\"'")))]


def _cue(sentence: str) -> Mode | None:
    if _DEFECT.search(sentence) and not sentence.endswith("?"):
        return None
    return next((mode for mode, cue in _CUES if cue.match(sentence)), None)


def _asks_for_change(sentence: str, cue: Mode | None) -> bool:
    if cue in (None, Mode.VERIFY, Mode.REVIEW, Mode.PLAN):
        # "zrób audyt" opens with a build verb but asks for a review.
        opens = cue is None and _CHANGE.match(sentence)
        return bool(opens or _THEN_CHANGE.search(sentence))
    return bool(_POLITE_CHANGE.match(sentence) or _THEN_FIX.search(sentence))


def route(raw: str) -> Route:
    text = raw.lower().replace("\u2019", "'")
    sentences = _sentences(text)
    cues = [(s, _cue(s)) for s in sentences]
    found = [c for _, c in cues if c is not None]
    if _NO_CHANGE.search(text):
        mode = next((c for c in found if c in READ_ONLY), Mode.ASK)
        return Route(mode=mode, reason="It says to change nothing.")
    if any(_asks_for_change(s, c) for s, c in cues):
        return Route(mode=Mode.IMPLEMENT, reason="It asks for a change.")
    if found:
        # Verification runs checks and answers nothing, so any question beside it wins.
        mode = next((c for c in found if c is not Mode.VERIFY), Mode.VERIFY)
        return Route(mode=mode, reason=_REASONS[mode])
    if text.rstrip().endswith("?"):
        return Route(mode=Mode.ASK, reason=_REASONS[Mode.ASK])
    return Route(mode=Mode.IMPLEMENT, reason="Nothing marks it as a question, so it is a change.")
