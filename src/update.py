#!/usr/bin/env python3
"""Hockeysenteret: henter ferske data og bygger index.html fra template.html.
Bruk: python3 -I update.py <template.html> <ut/index.html>
Kilder: api-web.nhle.com, site.api.espn.com, moneypuck.com, www.hockey.no, www.nrk.no, www.tv2.no, www.vg.no,
sf34-terminlister-prod-app.azurewebsites.net (tjenesten bak live.hockey.no)."""
import json, sys, re, html, gzip, urllib.request
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

OSLO = ZoneInfo("Europe/Oslo")
NIF = "https://sf34-terminlister-prod-app.azurewebsites.net/"
LEAGUES = {"ehl": 448981, "div1": 448684}  # EHL og HockeyLiga1 (1. divisjon), sesongen 2026/27


def get(url, raw=False):
    req = urllib.request.Request(url, headers={"Accept-Encoding": "gzip", "User-Agent": "hockeysenteret/1.0"})
    with urllib.request.urlopen(req, timeout=40) as r:
        b = r.read()
        if b[:2] == b"\x1f\x8b":
            b = gzip.decompress(b)
    return b.decode("utf-8") if raw else json.loads(b)


# ---------- NHL ----------
def nhl(today):
    B = "https://api-web.nhle.com/v1/"
    st = get(B + "standings/now")["standings"]
    teams = [dict(a=t["teamAbbrev"]["default"], n=t["teamName"]["default"], conf=t["conferenceName"], div=t["divisionName"],
                  gp=t["gamesPlayed"], w=t["wins"], l=t["losses"], otl=t["otLosses"], p=t["points"], gf=t["goalFor"], ga=t["goalAgainst"],
                  rw=t["regulationWins"], pct=round(t["pointPctg"], 3), strk=f"{t.get('streakCode', '')}{t.get('streakCount', '')}",
                  l10=f"{t['l10Wins']}-{t['l10Losses']}-{t['l10OtLosses']}", dseq=t["divisionSequence"], cseq=t["conferenceSequence"],
                  wc=t["wildcardSequence"], lseq=t["leagueSequence"]) for t in st]

    def game(g):
        pd = g.get("gameOutcome", {}).get("lastPeriodType") or g.get("periodDescriptor", {}).get("periodType")
        goals = [dict(t=x.get("teamAbbrev"), n=(x.get("name") or {}).get("default"), p=x.get("period"), tm=x.get("timeInPeriod"),
                      s=f"{x.get('awayScore')}-{x.get('homeScore')}", ast=", ".join((a.get("name") or {}).get("default", "") for a in x.get("assists", [])),
                      ty=x.get("strength", "").upper() if x.get("strength") in ("pp", "sh") else ("EN" if x.get("goalModifier") == "empty-net" else "")) for x in g.get("goals", [])]
        return dict(id=g["id"], d=g["gameDate"], t=g["startTimeUTC"], st=g["gameState"], a=g["awayTeam"]["abbrev"], h=g["homeTeam"]["abbrev"],
                    as_=g["awayTeam"].get("score"), hs=g["homeTeam"].get("score"), asog=g["awayTeam"].get("sog"), hsog=g["homeTeam"].get("sog"),
                    ot=pd if pd in ("OT", "SO") else "", v=(g.get("venue") or {}).get("default"), goals=goals)

    res = []
    for k in range(7, 0, -1):  # amerikanske datoer: siste sju dager
        d = (today - timedelta(days=k)).isoformat()
        res += [game(g) for g in get(B + f"score/{d}")["games"] if g.get("gameState") in ("OFF", "FINAL")]
    up = []
    for day in get(B + f"schedule/{today.isoformat()}")["gameWeek"]:
        if day["date"] <= (today + timedelta(days=6)).isoformat():
            for g in day["games"]:
                if g.get("gameState") in ("FUT", "PRE"):
                    up.append(dict(id=g["id"], d=day["date"], t=g["startTimeUTC"], a=g["awayTeam"]["abbrev"], h=g["homeTeam"]["abbrev"],
                                   v=(g.get("venue") or {}).get("default"), st=g.get("gameState")))
    sk = get(B + "skater-stats-leaders/current?categories=points,goals,assists&limit=10")
    go = get(B + "goalie-stats-leaders/current?categories=savePctg,goalsAgainstAverage,wins&limit=5")
    lead = lambda lst: [dict(n=f"{x['firstName']['default']} {x['lastName']['default']}", t=x["teamAbbrev"], v=x["value"], pos=x.get("position")) for x in lst]
    leaders = {k: lead(v) for k, v in sk.items()}
    leaders.update({k: lead(v) for k, v in go.items()})
    news = [dict(h=a.get("headline"), d=a.get("description"), t=a.get("published"), u=((a.get("links") or {}).get("web") or {}).get("href"))
            for a in get("https://site.api.espn.com/apis/site/v2/sports/hockey/nhl/news?limit=20")["articles"][:14]]
    # Kvalitetssikring mot ESPN sin resultattjeneste
    fix = {"TB": "TBL", "NJ": "NJD", "LA": "LAK", "SJ": "SJS", "UTAH": "UTA"}
    espn = {}
    for k in range(7, 0, -1):
        d = (today - timedelta(days=k)).isoformat()
        try:
            for e in get(f"https://site.api.espn.com/apis/site/v2/sports/hockey/nhl/scoreboard?dates={d.replace('-', '')}")["events"]:
                c = e["competitions"][0]
                tm = {x["homeAway"]: (fix.get(x["team"]["abbreviation"], x["team"]["abbreviation"]), int(x.get("score") or 0)) for x in c["competitors"]}
                det = c["status"]["type"].get("shortDetail", "")
                espn[(d, tm["away"][0], tm["home"][0])] = (tm["away"][1], tm["home"][1], "SO" if "SO" in det else ("OT" if "OT" in det else ""))
        except Exception:
            pass
    # Kampens tre stjerner (offisiell NHL-kåring)
    for g in res:
        try:
            ts = (get(f"https://api-web.nhle.com/v1/gamecenter/{g['id']}/landing").get("summary") or {}).get("threeStars") or []
            g["stars"] = [dict(n=(x.get("name") or {}).get("default"), t=x.get("teamAbbrev"), pos=x.get("position"),
                               st=(f"{x['savePctg'] * 100:.1f} % redninger" if x.get("position") == "G" and x.get("savePctg") is not None
                                   else f"{x.get('goals', 0)} mål, {x.get('assists', 0)} ass.")) for x in sorted(ts, key=lambda x: x.get("star", 9))]
        except Exception:
            g["stars"] = []
    for g in res:
        e = espn.get((g["d"], g["a"], g["h"]))
        g["chk"] = "?" if e is None else ("ok" if e == (g["as_"], g["hs"], g["ot"]) else f"ESPN: {e[0]}-{e[1]} {e[2]}".strip())
    tdev = [f"{t['a']}: {t['p']} poeng, men 2×{t['w']}+{t['otl']} = {2 * t['w'] + t['otl']}" for t in teams if t["p"] != 2 * t["w"] + t["otl"]]
    # Avansert statistikk fra MoneyPuck (gratis for ikke-kommersiell bruk, med kreditering)
    adv = []
    try:
        import csv, io
        season = today.year if today.month >= 9 else today.year - 1
        rows = list(csv.DictReader(io.StringIO(get(f"https://moneypuck.com/moneypuck/playerData/seasonSummary/{season}/regular/teams.csv", raw=True))))
        f5 = {r["team"]: r for r in rows if r["situation"] == "5on5"}
        for r in rows:
            if r["situation"] == "all":
                x = f5.get(r["team"], {})
                adv.append(dict(a=r["team"], gp=int(r["games_played"]), xg=float(x.get("xGoalsPercentage", 0)), cf=float(x.get("corsiPercentage", 0)),
                                xgf=round(float(r["xGoalsFor"]), 1), xga=round(float(r["xGoalsAgainst"]), 1), gf=int(float(r["goalsFor"])), ga=int(float(r["goalsAgainst"]))))
        adv.sort(key=lambda x: -x["xg"])
    except Exception as e:
        print("MoneyPuck feilet:", e)
    check = dict(espn_ok=sum(1 for g in res if g["chk"] == "ok"), espn_bad=[f"{g['a']}-{g['h']} {g['d']}: {g['chk']}" for g in res if g["chk"] not in ("ok", "?")],
                 espn_missing=sum(1 for g in res if g["chk"] == "?"), table_devs=tdev)
    return dict(check=check, adv=adv, teams=teams, results=res, upcoming=up, leaders=leaders, news=news, asof=st[0]["date"])


# ---------- MoneyPuck: NHL-spillere ----------
def mp_players(today):
    import csv, io
    season = today.year if today.month >= 9 else today.year - 1
    B = "https://moneypuck.com/moneypuck/playerData/"
    rd = lambda u: list(csv.DictReader(io.StringIO(get(B + u, raw=True))))
    bio = {r["playerId"]: r for r in rd("playerBios/allPlayersLookup.csv")}
    f = lambda r, k: float(r.get(k) or 0)

    def bioinfo(pid):
        b = bio.get(pid, {})
        age = None
        if b.get("birthDate"):
            y, m, d = map(int, b["birthDate"][:10].split("-"))
            age = today.year - y - ((today.month, today.day) < (m, d))
        cm = None
        mh = re.match(r"(\d+)' ?(\d+)", b.get("height") or "")
        if mh:
            cm = round((int(mh.group(1)) * 12 + int(mh.group(2))) * 2.54)
        kg = round(float(b["weight"]) * 0.4536) if b.get("weight") else None
        return dict(nat=b.get("nationality") or "", age=age, cm=cm, kg=kg, sh=b.get("shootsCatches") or "", no=b.get("primaryNumber") or "", born=(b.get("birthDate") or "")[:10])

    sk = rd(f"seasonSummary/{season}/regular/skaters.csv")
    five = {r["playerId"]: r for r in sk if r["situation"] == "5on5"}
    P = []
    for r in sk:
        if r["situation"] != "all" or int(r["games_played"] or 0) == 0:
            continue
        gp = int(r["games_played"]); x5 = five.get(r["playerId"], {})
        P.append(dict(id=r["playerId"], n=r["name"], t=r["team"], pos=r["position"], gp=gp, toi=round(f(r, "icetime") / 60 / gp, 1),
                      g=int(f(r, "I_F_goals")), a=int(f(r, "I_F_primaryAssists") + f(r, "I_F_secondaryAssists")), p=int(f(r, "I_F_points")),
                      xg=round(f(r, "I_F_xGoals"), 1), sog=int(f(r, "I_F_shotsOnGoal")), hit=int(f(r, "I_F_hits")), blk=int(f(r, "shotsBlockedByPlayer")),
                      pim=int(f(r, "I_F_penalityMinutes")), gs=round(f(r, "gameScore"), 1), oxg=round(f(x5, "onIce_xGoalsPercentage") * 100, 1) if x5 else None,
                      **bioinfo(r["playerId"])))
    P.sort(key=lambda x: (-x["p"], -x["g"]))
    G = []
    for r in rd(f"seasonSummary/{season}/regular/goalies.csv"):
        if r["situation"] != "all" or int(r["games_played"] or 0) == 0:
            continue
        sa, ga, xga = f(r, "ongoal"), f(r, "goals"), f(r, "xGoals")
        hd, hdg = f(r, "highDangerShots"), f(r, "highDangerGoals")
        G.append(dict(id=r["playerId"], n=r["name"], t=r["team"], gp=int(r["games_played"]), sa=int(sa), ga=int(ga), xga=round(xga, 1),
                      gsax=round(xga - ga, 1), sv=round(1 - ga / sa, 3) if sa else None, hdsv=round(1 - hdg / hd, 3) if hd else None, **bioinfo(r["playerId"])))
    G.sort(key=lambda x: -x["gsax"])
    return dict(skaters=P, goalies=G)


def fix_names(mp, teams):
    """MoneyPuck mangler bokstaver som ü, é og ä. Riktige navn hentes fra NHL-troppene."""
    names = {}
    for t in teams:
        try:
            r = get(f"https://api-web.nhle.com/v1/roster/{t['a']}/current")
        except Exception as e:
            print("Tropp feilet:", t["a"], e)
            continue
        for grp in ("forwards", "defensemen", "goalies"):
            for x in r.get(grp, []):
                names[str(x["id"])] = f"{x['firstName']['default']} {x['lastName']['default']}"
    for k in ("skaters", "goalies"):  # spillere utenfor troppene (f.eks. sendt ned): hent fra spillersiden
        for x in mp.get(k, []):
            if str(x["id"]) not in names:
                try:
                    r = get(f"https://api-web.nhle.com/v1/player/{x['id']}/landing")
                    names[str(x["id"])] = f"{r['firstName']['default']} {r['lastName']['default']}"
                except Exception:
                    pass
    n = 0
    for k in ("skaters", "goalies"):
        for x in mp.get(k, []):
            nm = names.get(str(x["id"]))
            if nm and nm != x["n"]:
                x["n"] = nm
                n += 1
    return n


# ---------- PuckPedia: lenker til kontraktssider ----------
# PuckPedia stenger ute automatisk henting, så appen lenker bare til sidene. Adressene følger navnet;
# unntakene under er kontrollert mot PuckPedias åpne sidekart 20. desember 2026.
PP_SLUG = {
    8481557: "matthew-boldy", 8482116: "tim-stuetzle", 8478483: "mitchell-marner", 8482078: "Lucas-Raymond",
    8478493: "joel-erikssonek", 8482665: "matthew-beniers", 8482175: "john-jason-peterka", 8478438: "thomas-novak",
    8485414: "benjamin-kindel", 8482157: "william-cuylle", 8482713: "matthew-samoskevich", 8480426: "charleedouard-dastous",
    8480064: "joshua-norris", 8480448: "parker--kelly", 8483500: "noah-stlund", 8481582: "nicholas-robertson",
    8482245: "artyom-zub", 8485512: "timmy-washe", 8482768: "fyodor-svechkov", 8478136: "jacob-middleton",
    8481030: "john-st-ivany", 8482475: "yegor-chinakhov", 8478840: "william-borgen", 8481546: "cameron-york",
    8481716: "dimitri-voronkov", 8481719: "maxwell-crozier", 8481708: "zachary-jones", 8480246: "nicklaus-perbix",
    8482655: "janis-jerome-moser", 8483481: "cameron-lund", 8475690: "christopher-tanev", 8477845: "trevor-vanriemsdyk",
    8482691: "aatu-raty", 8484987: "anton-silayev", 8481720: "nicholas-abruzzese", 8480259: "benjamin-jones",
    8482929: "emil-martinsen-lilleberg", 8484392: "felix-unger-sorum", 8483512: "matthew-savoie", 8483436: "artyom-duda",
    8479423: "alexander-nylander", 8482076: "nicolas-daws", 8482949: "arseni-sergeyev", 8483668: "niklas-kokko",
    8478916: "joel-daccord", 8483526: None,  # Danil Zhilkin: ingen sikker side funnet
}


def pp_slug(pid, name):
    pid = int(pid)
    if pid in PP_SLUG:
        return PP_SLUG[pid]
    import unicodedata
    n = name.replace("ø", "o").replace("Ø", "O").replace("æ", "ae").replace("ß", "ss")
    n = "".join(c for c in unicodedata.normalize("NFD", n) if not unicodedata.combining(c)).lower()
    return re.sub(r"[^a-z0-9]+", "-", re.sub(r"[.'’]", "", n)).strip("-")


def add_pp(mp):
    for k in ("skaters", "goalies"):
        for x in mp.get(k, []):
            s = pp_slug(x["id"], x["n"])
            if s:
                x["pp"] = s


# Kontrakter for nordmennene. Lagt inn for hånd 20. desember 2026 fra PuckPedia, kontrollert mot Spotrac,
# CapWages og nyhetssaker. Oppdateres bare når brukeren ber om det. Beløp i amerikanske dollar.
NOR_CONTRACT = {
    8475692: dict(cap=1000000, season=1000000, term="1 år (2026/27)", ends="Sommeren 2027", status="Fri agent uten begrensninger (UFA)",
                  note="Signert med Los Angeles 1. juli 2026. Kontrakten har bonuser i tillegg; beløpene er ikke bekreftet."),
    8482929: dict(cap=800000, season=850000, term="2 år (2025/26–2026/27)", ends="Sommeren 2027", status="Begrenset fri agent (RFA)",
                  note="Forlengelse signert med Tampa Bay i juli 2024."),
    8484859: dict(cap=941667, season=None, term="3 år, rookiekontrakt (2026/27–2028/29)", ends="Sommeren 2029", status="Begrenset fri agent (RFA)",
                  note="Signert med Anaheim i juli 2024. Kontrakten ble skjøvet to sesonger fordi han spilte for få NHL-kamper."),
    8484794: dict(cap=953750, season=None, term="3 år, rookiekontrakt (til og med 2027/28)", ends="Sommeren 2028", status="Begrenset fri agent (RFA)",
                  note="Signert med Detroit 11. juli 2024. Kontrakten ble skjøvet én sesong."),
}


# ---------- Nordmenn i NHL (utvalg bestemt av brukeren) ----------
NOR_NHL = [8475692, 8482929, 8484859, 8484794]  # Zuccarello, Lilleberg, Solberg, Brandsegg-Nygård
TEAM_SOCIAL = {  # lagenes offisielle kontoer: NHL.com-sti, Instagram, X, Facebook
    "LAK": ("kings", "lakings", "LAKings", "LAKings"), "TBL": ("lightning", "tblightning", "TBLightning", "TampaBayLightning"),
    "ANA": ("ducks", "anaheimducks", "AnaheimDucks", "AnaheimDucks"), "DET": ("redwings", "detroitredwings", "DetroitRedWings", "DetroitRedWings"),
}
# Utvalgte innlegg fra sosiale medier (manuelt søk 3. desember 2026; oppdateres bare når brukeren ber om det)
SOCIAL_POSTS = {
    8475692: [("2026-10-26", "LA Kings PR på X", "Kings plasserte Zuccarello på skadelisten (IR). Ingen detaljer om skaden.", "https://x.com/LAKingsPR/status/2114843262074691943"),
              ("2026-07-01", "PuckPedia på X", "Ettårskontrakt med Kings: 1 million dollar i lønn og inntil 5,5 millioner i bonuser.", "https://x.com/PuckPedia/status/2072457791910867064")],
    8482929: [("2026-10-10", "Eduardo Encina via X", "Jon Cooper: Lilleberg spiller ikke i dag, men kan være aktuell til neste kamp.", "https://x.com/GameDayNewsNHL/status/2109048200376336683"),
              ("2026-03-28", "Eduardo Encina på X", "Tilbake 17 dager etter at en puck knuste overkjeven, med helvisir.", "https://x.com/EddieInTheYard/status/2037936648709632270"),
              ("2026-03-07", "Tampa Bay Lightning på X", "Kjevebrudd på trening i Minnesota, ute i omtrent to uker.", "https://x.com/TBLightning/status/2030402316193431724")],
    8484859: [("2026-12-03", "Daily Faceoff på X", "Kantserov og Stian Solberg trekkes fram i Daily Faceoff Live.", "https://x.com/DailyFaceoff/status/2128537026459050470"),
              ("2026-11-19", "Anaheim Ducks på X", "Hentet opp fra farmerlaget San Diego Gulls.", "https://x.com/AnaheimDucks/status/2123511215385121088"),
              ("2026-05-31", "Anaheim Ducks på X", "Ducks gratulerer Solberg og Norge med VM-bronsen.", "https://x.com/AnaheimDucks/status/2061133971992535425")],
    8484794: [("2026-03-07", "Ansar Khan på X", "Hentet opp til Detroit etter ni poeng på fire kamper for Grand Rapids.", "https://x.com/AnsarKhanMLive/status/2030327082681561311"),
              ("2026-03-02", "Max Bultman på X", "Ukens spiller i AHL: fem mål og én assist på tre kamper.", "https://x.com/m_bultman/status/2028531884804678107"),
              ("2025-10-12", "nitten.no på X", "Andre NHL-kamp da Detroit snudde 0–2 til 6–3 mot Toronto.", "https://x.com/nitten_no/status/1977270786408038829")],
}
EXTRA_LINKS = {8475692: [("Facebook-side (ikke bekreftet offisiell)", "https://www.facebook.com/matszucca/")]}


def nor_nhl(mp):
    from urllib.parse import quote
    by_id = {x["id"]: x for x in (mp or {}).get("skaters", [])}
    out = []
    for pid in NOR_NHL:
        try:
            d = get(f"https://api-web.nhle.com/v1/player/{pid}/landing")
        except Exception as e:
            print("NHL-spiller feilet:", pid, e); continue
        name = f"{d['firstName']['default']} {d['lastName']['default']}"
        ss = ((d.get("featuredStats") or {}).get("regularSeason") or {}).get("subSeason") or {}
        car = ((d.get("featuredStats") or {}).get("regularSeason") or {}).get("career") or {}
        m = by_id.get(str(pid), {})
        if m:  # rett navn og nasjon i MoneyPuck-listen
            m["n"], m["nat"] = name, "NOR"
        team = d.get("currentTeamAbbrev")
        dr = d.get("draftDetails") or {}
        soc = TEAM_SOCIAL.get(team)
        links = [("NHL.com-profil", f"https://www.nhl.com/player/{d.get('playerSlug') or pid}"),
                 ("Kontrakt på PuckPedia", f"https://puckpedia.com/player/{pp_slug(pid, name)}"),
                 ("Nyheter (Google Nyheter)", f"https://news.google.com/search?q={quote(chr(34) + name + chr(34))}&hl=no&gl=NO&ceid=NO:no"),
                 ("Elite Prospects", f"https://www.eliteprospects.com/search/player?q={quote(name)}")]
        if soc:
            links += [("Lagets nyheter på NHL.com", f"https://www.nhl.com/{soc[0]}/news"), ("Lagets Facebook", f"https://www.facebook.com/{soc[3]}"), ("Lagets Instagram", f"https://www.instagram.com/{soc[1]}/"), ("Lagets X", f"https://x.com/{soc[2]}")]
        links += EXTRA_LINKS.get(pid, [])
        out.append(dict(id=pid, n=name, t=team, team=(d.get("fullTeamName") or {}).get("default"), pos=d.get("position"), no=d.get("sweaterNumber"),
                        born=d.get("birthDate"), city=(d.get("birthCity") or {}).get("default"), cm=d.get("heightInCentimeters"), kg=d.get("weightInKilograms"),
                        sh=d.get("shootsCatches"), draft=(f"{dr['year']}, runde {dr['round']}, nr. {dr['overallPick']} totalt ({dr['teamAbbrev']})" if dr else "Ikke draftet"),
                        gp=ss.get("gamesPlayed", 0), g=ss.get("goals", 0), a=ss.get("assists", 0), p=ss.get("points", 0), pm=ss.get("plusMinus", 0),
                        sog=ss.get("shots", 0), spct=round((ss.get("shootingPctg") or 0) * 100, 1), ppp=ss.get("powerPlayPoints", 0), pim=ss.get("pim", 0),
                        gwg=ss.get("gameWinningGoals", 0), cgp=car.get("gamesPlayed", 0), cg=car.get("goals", 0), ca=car.get("assists", 0), cp=car.get("points", 0),
                        toi=m.get("toi"), hit=m.get("hit"), blk=m.get("blk"), xg=m.get("xg"), oxg=m.get("oxg"), gs=m.get("gs"),
                        last5=[dict(d=x.get("gameDate"), o=x.get("opponentAbbrev"), h=x.get("homeRoadFlag"), g=x.get("goals", 0), a=x.get("assists", 0),
                                    pm=x.get("plusMinus", 0), s=x.get("shots", 0), toi=x.get("toi")) for x in (d.get("last5Games") or [])],
                        links=links, contract=NOR_CONTRACT.get(pid), social=[dict(d=a, s=b, t=c, u=u) for a, b, c, u in SOCIAL_POSTS.get(pid, [])]))
    return out


# ---------- hockey.no nyheter ----------
def hno():
    h = get("https://www.hockey.no/nyheter/", raw=True)
    out = []
    for m in re.finditer(r'<a href="(/nyheter/[^"]+)" class="news-item.*?box-badge[^>]*>(.*?)</div>.*?title-small">(.*?)</div>(?:\s*<div class="font-byline">(.*?)</div>)?\s*<p>(.*?)</p>', h, re.S):
        u, cat, t, d, p = m.groups()
        out.append(dict(u="https://www.hockey.no" + u, c=html.unescape(cat).strip(), h=html.unescape(t).strip(),
                        t=html.unescape(d or "").strip(), d=html.unescape(re.sub("<[^>]+>", "", p)).strip()))
    return out[:12]


# ---------- NRK, TV 2, VG (RSS) ----------
NHL_WORDS = r"\b(NHL|Zuccarello|Lilleberg|Brandsegg-Nygård|Stian Solberg|Lightning|Canadiens|Maple Leafs|Bruins|Rangers|Edmonton|Penguins|Senators|Islanders|Devils|Flyers|Capitals|Hurricanes|Panthers|Red Wings|Sabres|Blue Jackets|Blackhawks|Avalanche|Predators|Flames|Canucks|Kraken|Golden Knights|Sharks|Ducks|Mammoth)\b"
HOCKEY = re.compile(r"ishockey|hockey|\b(NHL|EHL|Storhamar|Frisk Asker|Stavanger Oilers|Comet Halden|Manglerud Star|Zuccarello|Lilleberg|Brandsegg-Nygård)\b", re.I)
EHL_WORDS = re.compile(r"\b(EHL|Vålerengas?|Storhamar|Frisk Asker|Stavanger Oilers|Nidaros|Stjernen|Narvik|Ringerike|Lillehammer|Sparta)\b")
DIV1_WORDS = re.compile(r"1\. divisjon|HockeyLiga1|\b(Comet|Gjøvik|Lørenskog|Manglerud Star|Grüner|Tromsø Ishockey|Kongsvinger|Ski Ishockey)\b")


def rss_news():
    import xml.etree.ElementTree as ET
    from email.utils import parsedate_to_datetime
    feeds = [("NRK", "https://www.nrk.no/sport/siste.rss"), ("NRK", "https://www.nrk.no/sport/toppsaker.rss"),
             ("TV 2", "https://www.tv2.no/rss/sport/ishockey"), ("VG", "https://www.vg.no/rss/feed/?categories=1072")]
    out, seen = [], set()
    for src, url in feeds:
        try:
            root = ET.fromstring(get(url, raw=True))
        except Exception as e:
            print("RSS feilet:", src, e); continue
        for i in root.iter("item"):
            t, d, link = (i.findtext("title") or "").strip(), (i.findtext("description") or "").strip(), (i.findtext("link") or "").split("?utm")[0]
            cats = " ".join((c.text or "") for c in i.findall("category")).lower()
            if src == "NRK" and "ishockey" not in cats: continue
            if src == "TV 2" and "ishockey" not in cats: continue
            if src == "VG" and not HOCKEY.search(t + " " + d): continue
            if link in seen: continue
            seen.add(link)
            try:
                ts = parsedate_to_datetime(i.findtext("pubDate")).astimezone(ZoneInfo("UTC")).strftime("%Y-%m-%dT%H:%M:%SZ")
            except Exception:
                ts = ""
            txt = t + " " + d
            lg = "nhl" if re.search(NHL_WORDS, txt) else ("div1" if DIV1_WORDS.search(txt) else ("ehl" if EHL_WORDS.search(txt) else "norge"))
            out.append(dict(h=t, d=re.sub("<[^>]+>", "", html.unescape(d))[:300], t=ts, u=link, c=src, lg=lg))
    out.sort(key=lambda x: x["t"], reverse=True)
    return out[:30]


# ---------- EHL / 1. divisjon ----------
def clean(n):
    n = n.strip()
    for a, b in [("IF Frisk Asker Hockey", "Frisk Asker"), ("Stjernen Hockey Fredrikstad", "Stjernen"), ("Storhamar IL Ishockeygruppen", "Storhamar"),
                 ("Manglerud Star Ishockey, IL", "Manglerud Star"), ("Kongsvinger IL - Ishockey", "Kongsvinger"), ("Grüner Ishockey IL", "Grüner"),
                 ("Stavanger Oilers", "Stavanger")]:
        n = n.replace(a, b)
    n = re.sub(r"\b(Ishockeyklubb|Ishockey|IHK|Hockey|Elite)\b", "", n)
    return re.sub(r"\s+", " ", n).strip()


def league(tid, now):
    raw = get(NIF + f"ta/TournamentStandings/?tournamentId={tid}")
    z0 = lambda v: v or 0
    st = [dict(pos=x["position"], n=clean(x["orgName"]), gp=x["matches"], w=z0(x["victoriesFulltimeTotal"]),
               otw=z0(x["victoriesOvertimeTotal"]) + z0(x["victoriesPenaltiesTotal"]), otl=z0(x["lossesOvertimeTotal"]) + z0(x["lossesPenaltiesTotal"]),
               l=z0(x["lossesFulltimeTotal"]), gf=x["goalsScored"], ga=x["goalsConceeded"], p=x["totalPoints"], pim=x["penaltyMinutes"],
               hr=x["homeRecord"], ar=x["awayRecord"]) for x in raw if x["matches"] is not None]
    missing = [clean(x["orgName"]) for x in raw if x["matches"] is None]
    ms = get(NIF + f"ta/TournamentMatches/?tournamentId={tid}")["matches"]
    res, up, nres = [], [], 0
    for z in ms:
        t = f"{z['matchDate'][:10]}T{z['matchStartTime'] // 100:02d}:{z['matchStartTime'] % 100:02d}"
        end = z.get("matchEndTime") or (z["matchStartTime"] + 230)
        end_dt = datetime.fromisoformat(f"{z['matchDate'][:10]}T{min(end // 100, 23):02d}:{end % 100 if end % 100 < 60 else 59:02d}").replace(tzinfo=OSLO)
        g = dict(id=z["matchId"], t=t, h=clean(z["hometeamOrgName"]), a=clean(z["awayteamOrgName"]), v=z.get("activityAreaName"),
                 sp=z.get("spectators"), r=z.get("roundName"))
        mr = z.get("matchResult") or {}
        if mr.get("matchEndResult"):
            nres += 1
            if end_dt <= now:  # bare ferdigspilte kamper som resultater
                g.update(hs=mr["homeGoals"], as_=mr["awayGoals"])
                res.append(g)
        elif datetime.fromisoformat(t).replace(tzinfo=OSLO) >= now - timedelta(hours=3):
            up.append(g)
    res.sort(key=lambda g: g["t"])
    up.sort(key=lambda g: g["t"])
    week = (now - timedelta(days=7)).strftime('%Y-%m-%dT%H:%M')
    res = [g for g in res if g['t'] >= week] or res[-5:]  # siste ukes resultater
    for g in res:
        try:
            gl, hs, as_ = [], 0, 0
            for x in get(NIF + f"icehockey/Match/Goals/{g['id']}"):
                if x.get("homeOrAwayTeam") == "H":
                    hs += 1
                else:
                    as_ += 1
                pt = str(x.get("periodTime") or "").zfill(4)
                ast = ", ".join(filter(None, [f"{x.get('firstAssistFirstName') or ''} {x.get('firstAssistLastName') or ''}".strip(),
                                              f"{x.get('secondAssistFirstName') or ''} {x.get('secondAssistLastName') or ''}".strip()]))
                gl.append(dict(n=f"{x['firstName']} {x['lastName']}", t=x["teamShortName"], p=x["periodName"].replace(" periode", ". p").replace("..", "."),
                               tm=f"{pt[:2]}:{pt[2:]}", s=f"{hs}-{as_}", ty=x.get("goalType"), ast=ast))
        except Exception:
            gl = []
        # Kampens poengtoppere (beregnet: flest poeng, så mål, så skudd) – forbundet publiserer ikke kampens stjerner
        try:
            pl = [x for x in get(NIF + f"icehockey/Match/Players/{g['id']}") if (x.get("pts") or 0) > 0]
            pl.sort(key=lambda x: (-(x.get("pts") or 0), -(x.get("goalsScored") or 0), -(x.get("shots") or 0)))
            g["tops"] = [dict(n=f"{x['firstName']} {x['lastName']}", t=x["teamShortName"], g=x.get("goalsScored") or 0, a=x.get("assists") or 0) for x in pl[:3]]
        except Exception:
            g["tops"] = []
        if not gl or gl[-1]["s"] != f"{g['hs']}-{g['as_']}":
            g["nogoals"] = True  # målscorere i kilden stemmer ikke med resultatet: vis dem ikke
        else:
            g["goals"] = gl
            ps = {x["p"].lower() for x in gl}
            g["ot"] = "OT" if any("overtime" in p or "forl" in p for p in ps) else ""
    P = [dict(n=f"{x['firstName']} {x['lastName']}", t=x["teamShortName"], gp=x["gamesPlayed"], g=x["goalsScored"], a=x["assists"],
              p=x["goalsScored"] + x["assists"], pim=x["pim"], ppg=x["powerPlayGoals"], pos=x.get("position"))
         for x in get(NIF + f"icehockey/TournamentPlayers/{tid}?")]
    P.sort(key=lambda x: (-x["p"], -x["g"], x["gp"]))
    gk = [dict(n=f"{x['firstName']} {x['lastName']}", t=x["teamShortName"], gp=x["gamesPlayed"], w=x["wins"], gaa=x["gaa"], sv=x["svPct"], so=x["so"])
          for x in get(NIF + f"icehockey/tournamentGoalieLeaders/{tid}?")]
    # Kvalitetssikring: regn ut kamper, mål og seire fra kampresultatene og sammenlign med forbundets tabell
    calc = {}
    for z in ms:
        mr = z.get("matchResult") or {}
        if not mr.get("matchEndResult"):
            continue
        for side, gf, ga in (("hometeamOrgName", mr["homeGoals"], mr["awayGoals"]), ("awayteamOrgName", mr["awayGoals"], mr["homeGoals"])):
            c = calc.setdefault(clean(z[side]), dict(gp=0, gf=0, ga=0, wins=0))
            c["gp"] += 1; c["gf"] += gf; c["ga"] += ga; c["wins"] += gf > ga
    devs = []
    for t in st:
        c = calc.get(t["n"])
        if not c:
            devs.append(f"{t['n']}: ingen kampresultater funnet"); continue
        for k, lbl, tv in (("gp", "kamper", t["gp"]), ("gf", "mål for", t["gf"]), ("ga", "mål mot", t["ga"]), ("wins", "seire", t["w"] + t["otw"])):
            if c[k] != tv:
                devs.append(f"{t['n']}: {lbl} {tv} i tabellen, {c[k]} fra kampene")
    check = dict(n=nres, devs=devs, goals_ok=sum(1 for g in res if g.get("goals")), goals_bad=sum(1 for g in res if g.get("nogoals")))
    return dict(check=check, missing=missing, table=st, results=res[::-1], upcoming=up[:max(10, sum(1 for g in up if g['t'] <= (now + timedelta(days=7)).strftime('%Y-%m-%dT%H:%M')))], players=P, goalies=gk, nres=nres, nall=len(ms))


def main():
    tpl, out = sys.argv[1], sys.argv[2]
    now = datetime.now(OSLO)
    mnd = ["januar", "februar", "mars", "april", "mai", "juni", "juli", "august", "september", "oktober", "november", "desember"]
    d = dict(updated=f"{now.day}. {mnd[now.month - 1]} {now.year}, kl. {now:%H.%M}")
    d["nhl"] = nhl(now.date())
    try:
        d["nhl"]["mp"] = mp_players(now.date())
        print("Navn rettet fra NHL-troppene:", fix_names(d["nhl"]["mp"], d["nhl"]["teams"]))
        add_pp(d["nhl"]["mp"])
    except Exception as e:
        print("MoneyPuck-spillere feilet:", e)
    d["nhl"]["nor"] = nor_nhl(d["nhl"].get("mp"))
    d["hno"] = hno()
    d["rss"] = rss_news()
    for k, tid in LEAGUES.items():
        d[k] = league(tid, now)
    for k in ("ehl", "div1"):
        assert d[k]["table"], f"tom tabell for {k}"
    assert d["nhl"]["teams"], "tom NHL-tabell"
    s = json.dumps(d, ensure_ascii=False).replace("</", "<\\/")
    page = open(tpl, encoding="utf-8").read()
    assert "__DATA__" in page
    open(out, "w", encoding="utf-8").write(page.replace("__DATA__", s))
    print("OK", d["updated"], {k: (len(d[k]["table"]), len(d[k]["results"]), len(d[k]["upcoming"])) for k in ("ehl", "div1")},
          "NHL", len(d["nhl"]["results"]), len(d["nhl"]["upcoming"]), "nyheter", len(d["nhl"]["news"]), len(d["hno"]), len(d["rss"]),
          "ESPN-sjekk", d["nhl"]["check"]["espn_ok"], "avvik", len(d["nhl"]["check"]["espn_bad"]), "MoneyPuck", len(d["nhl"]["adv"]), "spillere", len(d["nhl"].get("mp", {}).get("skaters", [])), "nordmenn", [x["n"] for x in d["nhl"]["nor"]],
          "tabellavvik", {k: len(d[k]["check"]["devs"]) for k in ("ehl", "div1")})


if __name__ == "__main__":
    main()
