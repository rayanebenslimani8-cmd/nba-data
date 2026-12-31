#!/usr/bin/env python3
"""Mise à jour de data.json pour l'appli « NBA équipe par équipe ».

Se lance dans un dossier contenant data.json :
  python3 update.py facts facts.txt    applique résultats, chiffres, calendrier, blessures, joueurs
  python3 update.py brief              affiche les chiffres utiles pour écrire les textes demandés
  python3 update.py texts texts.json   insère les analyses et les textes d'équipe
  python3 update.py check              contrôle final (code de sortie 0 = publiable)

facts.txt contient des sections, toutes facultatives :
  [results]  lignes NBA.com « Teams Box Scores » ; les lignes `- row "..."` de l'instantané conviennent
             TEAM MATCHUP DATE W/L MIN PTS FGM FGA FG% 3PM 3PA 3P% FTM FTA FT% OREB DREB REB AST STL BLK TOV PF +/-
  [advanced] lignes NBA.com « Teams Advanced », 10 derniers matchs, les 30 équipes
  [schedule] Thu, Jan 7, 2027 | 7:00p | Visiteur | Domicile   (heure de l'Est, format Basketball-Reference)
             (la date peut aussi être écrite 2027-01-07)
  [injuries] CODE | Joueur | out|q|p|gone | raison courte en français | retour estimé AAAA-MM-JJ ou -
             liste COMPLÈTE des 30 équipes : elle remplace l'ancienne
  [players]  lignes NBA.com « Players Traditional », 10 derniers matchs, toutes les lignes (le lundi)
  [odds]     VISITEUR DOMICILE probabilité_visiteur   (facultatif)

texts.json :
  {"matches": {"<id>": {"pick": "BOS", "conf": "faible|moyenne|forte", "title": "...", "lead": "...",
                        "keys": ["...", "...", "..."], "swing": "...", "opinion": "..."}},
   "teams": {"BOS": "..."}}

Variable NBA_NOW (date ISO) : remplace l'heure courante, pour les essais.
"""
import datetime as dt
import json
import os
import re
import sys
import unicodedata
from zoneinfo import ZoneInfo

ET, PARIS = ZoneInfo('America/New_York'), ZoneInfo('Europe/Paris')
NOW = dt.datetime.fromisoformat(os.environ['NBA_NOW']) if os.environ.get('NBA_NOW') else dt.datetime.now(PARIS)
NOW = NOW.astimezone(PARIS)
TODAY = NOW.astimezone(ET).date()          # date de la soirée NBA à venir (heure de l'Est)
STAMP = f'{NOW:%d/%m}'
DAYS = ['Lun.', 'Mar.', 'Mer.', 'Jeu.', 'Ven.', 'Sam.', 'Dim.']
MONTHS = ['', 'janvier', 'février', 'mars', 'avril', 'mai', 'juin', 'juillet', 'août', 'septembre', 'octobre', 'novembre', 'décembre']
CITY = dict(zip("ATL BOS BKN CHA CHI CLE DAL DEN DET GSW HOU IND LAC LAL MEM MIA MIL MIN NOP NYK OKC ORL PHI PHX POR SAC SAS TOR UTA WAS".split(),
    "Atlanta,Boston,Brooklyn,Charlotte,Chicago,Cleveland,Dallas,Denver,Detroit,Golden State,Houston,Indiana,les Clippers,les Lakers,Memphis,Miami,Milwaukee,Minnesota,La Nouvelle-Orléans,New York,Oklahoma City,Orlando,Philadelphie,Phoenix,Portland,Sacramento,San Antonio,Toronto,Utah,Washington".split(',')))
CONF = ('faible', 'moyenne', 'forte')
ERRORS, WARNINGS = [], []
D = None


def die(msg):
    print('ERREUR :', msg)
    sys.exit(1)


def load():
    global D
    D = json.load(open('data.json', encoding='utf-8'))
    if 'meta' not in D:
        die('data.json sans bloc meta : ce n’est pas le bon fichier.')


def save():
    D['meta']['updated'] = NOW.replace(microsecond=0).isoformat()
    with open('data.json', 'w', encoding='utf-8') as fh:
        json.dump(D, fh, ensure_ascii=False, separators=(',', ':'))


def day(iso):
    return dt.date.fromisoformat(iso)


def short(iso):
    return f'{day(iso):%d/%m}'


def season_date(mmdd):
    month, dom = map(int, mmdd.split('/'))
    return dt.date(2026 if month >= 9 else 2027, month, dom)


def code_of(name):
    name = name.strip()
    for c, t in D['teams'].items():
        nick = {'MIN': 'Timberwolves', 'POR': 'Trail Blazers'}.get(c, t['nick'])
        if name == t['name'] or name.endswith(' ' + nick):
            return c
    die(f'équipe inconnue : {name}')


def norm(s):
    s = unicodedata.normalize('NFKD', s)
    s = ''.join(ch for ch in s if not unicodedata.combining(ch)).lower()
    s = re.sub(r"[.'’]", '', s)
    return re.sub(r'\s+(jr|sr|ii|iii|iv|v)$', '', s).strip()


def short_name(full, players):
    """Retrouve le nom affiché dans l'effectif à partir d'un nom complet."""
    f = norm(full)
    for p in players:
        if norm(p['n']) == f:
            return p['n']
    found = []
    for p in players:
        initial = re.fullmatch(r'([A-Z])\.\s?(.+)', p['n'])
        if initial:
            if f[0] == initial[1].lower() and f.endswith(' ' + norm(initial[2])):
                found.append(p['n'])
        elif f.endswith(' ' + norm(p['n'])):
            found.append(p['n'])
    return max(found, key=len) if found else None


# ---------------------------------------------------------------- lecture des faits

def sections(path):
    out, cur = {}, None
    for line in open(path, encoding='utf-8'):
        line = line.rstrip('\n')
        head = re.fullmatch(r'\s*\[(results|advanced|schedule|injuries|players|odds)\]\s*', line)
        if head:
            cur = out.setdefault(head[1], [])
            continue
        if not line.strip() or line.lstrip().startswith('#') or 'more lines below' in line or line.strip().startswith(('- rowgroup', '```', '- cell', '- link', '- /url')):
            continue
        if cur is None:
            die(f'ligne hors section : {line[:80]}')
        quoted = re.search(r'row "(.*)"', line)
        text = quoted[1] if quoted else line.strip()
        if quoted and line.lstrip().startswith("- '"):
            text = text.replace("''", "'")
        if text.startswith(('Team Match Up', 'TEAM GP', 'Player Team', 'Date | Start')):
            continue
        cur.append(text)
    return out


def apply_results(rows):
    games = {}
    pat = re.compile(r'([A-Z]{3}) ([A-Z]{3}) (vs\.|@) ([A-Z]{3}) (\d\d)/(\d\d)/(\d{4}) ([WL]) (\d+) (.+)')
    for row in rows:
        m = pat.fullmatch(row)
        if not m:
            die(f'[results] ligne illisible : {row[:90]}')
        team, first, sep, opp, mo, dd, yy, wl, mins, rest = m.groups()
        v = rest.split()
        if len(v) != 19 or team != first or team not in D['teams'] or opp not in D['teams']:
            die(f'[results] colonnes inattendues : {row[:90]}')
        if int(mins) < 235:
            die(f'[results] match pas terminé ({team}, {mins} min)')
        g = dict(team=team, opp=opp, home=sep == 'vs.', win=wl == 'W', ot=int(mins) >= 260, date=dt.date(int(yy), int(mo), int(dd)))
        for key, i in (('pts', 0), ('fgm', 1), ('fga', 2), ('tpm', 4), ('tpa', 5), ('ftm', 7), ('fta', 8), ('oreb', 10), ('dreb', 11), ('ast', 13), ('stl', 14), ('blk', 15), ('tov', 16)):
            g[key] = int(v[i])
        g['pm'] = int(float(v[18]))
        if g['pts'] != 2 * g['fgm'] + g['tpm'] + g['ftm']:
            die(f'[results] points incohérents : {row[:90]}')
        games[(g['date'], team)] = g
    added = 0
    for (date, team), g in sorted(games.items()):
        other = games.get((date, g['opp']))
        if not other or other['opp'] != team or other['home'] == g['home']:
            die(f'[results] il manque la ligne adverse de {team} le {date}')
        if g['pm'] != g['pts'] - other['pts'] or g['win'] != (g['pts'] > other['pts']):
            die(f'[results] score incohérent pour {team} le {date}')
        log = D['games'][team]
        mmdd = f'{date:%m/%d}'
        if any(x['date'] == mmdd for x in log) or date < season_date(log[-1]['date']):
            continue
        entry = {k: g[k] for k in ('home', 'opp', 'win', 'pts', 'fgm', 'fga', 'tpm', 'tpa', 'ftm', 'fta', 'oreb', 'dreb', 'ast', 'stl', 'blk', 'tov', 'pm', 'ot')}
        entry.update(date=mmdd, opts=other['pts'])
        log.append(entry)
        log.sort(key=lambda x: season_date(x['date']), reverse=True)
        del log[10:]
        w, l = map(int, D['teams'][team]['season'].split('-'))
        D['teams'][team]['season'] = f'{w + g["win"]}-{l + (not g["win"])}'
        D['meta']['through'] = max(D['meta']['through'], date.isoformat())
        added += 1
    graded = 0
    for (date, team), g in games.items():
        if g['home']:
            continue
        away, home, hs = team, g['opp'], games[(date, g['opp'])]['pts']
        for m in D['matches']:
            if (m['date'], m['away'], m['home']) == (date.isoformat(), away, home) and m['res'] is None:
                m['res'] = [g['pts'], hs, g['ot']]
                if m['pick']:
                    m['ok'] = m['pick'] == (away if g['pts'] > hs else home)
                    D['history'].append({'date': m['date'], 'away': away, 'home': home, 'as': g['pts'], 'hs': hs, 'ot': g['ot'], 'pick': m['pick'], 'conf': m['conf'], 'ok': m['ok']})
                    graded += 1
    print(f'résultats : {added // 2} matchs ajoutés, {graded} pronostics jugés')


def apply_advanced(rows):
    seen = set()
    for row in rows:
        t = row.split()
        i = next((k for k in range(1, len(t)) if t[k].isdigit()), None)
        if i is None or len(t) - i != 19:
            die(f'[advanced] ligne illisible : {row[:90]}')
        c = code_of(' '.join(t[1:i]))
        v = [float(x.replace(',', '')) for x in t[i:]]
        gp, w, l = map(int, v[:3])
        log = D['games'][c]
        mine = sum(g['win'] for g in log)
        if gp == 10 and (w, l) != (mine, len(log) - mine):
            die(f'[advanced] {c} : {w}-{l} sur NBA.com contre {mine}-{len(log) - mine} ici, il manque des résultats')
        D['teams'][c].update(ORtg=v[4], DRtg=v[5], OREBp=v[10], DREBp=v[11], TOVp=v[13], eFG=v[14], TS=v[15], pace=v[16])
        seen.add(c)
    if len(seen) != 30:
        die(f'[advanced] {len(seen)} équipes sur 30')
    print('chiffres d’équipe : 30 mis à jour')


def apply_schedule(rows):
    added, changed, skipped = 0, 0, 0
    for row in rows:
        parts = [p.strip() for p in row.split('|') if p.strip()]
        if len(parts) != 4:
            die(f'[schedule] ligne illisible : {row[:90]}')
        when, clock, away_name, home_name = parts
        if re.fullmatch(r'\d{4}-\d\d-\d\d', when):
            date = day(when)
        else:
            date = dt.datetime.strptime(re.sub(r'^\w{3}, ', '', when), '%b %d, %Y').date()
        t = re.fullmatch(r'(\d{1,2}):(\d\d)\s*([ap])m?', clock.lower())
        if not t:
            die(f'[schedule] heure illisible : {clock}')
        hour = int(t[1]) % 12 + (12 if t[3] == 'p' else 0)
        away, home = code_of(away_name), code_of(home_name)
        if not TODAY <= date <= TODAY + dt.timedelta(days=6):
            skipped += 1
            continue
        ts = dt.datetime(date.year, date.month, date.day, hour, int(t[2]), tzinfo=ET).astimezone(PARIS)
        stamp = ts.isoformat()
        same = [m for m in D['matches'] if (m['date'], m['away'], m['home']) == (date.isoformat(), away, home)]
        label = dict(ts=stamp, day=f'{DAYS[ts.weekday()]} {ts:%d/%m}', time=f'{ts:%H:%M}')
        if same:
            if same[0]['res'] is None and same[0]['ts'] != stamp:
                same[0].update(label)
                changed += 1
            continue
        D['matches'].append({'id': f'{away}-{home}-{date:%m%d}'.lower(), 'away': away, 'home': home, 'date': date.isoformat(), **label,
                             'pick': None, 'conf': None, 'tags': None, 'title': '', 'lead': '', 'shots': '', 'keys': [], 'swing': '', 'opinion': '',
                             'pAway': None, 'est': None, 'written': None, 'basis': None, 'res': None, 'd': 0})
        added += 1
    print(f'calendrier : {added} matchs ajoutés, {changed} horaires modifiés, {skipped} hors des 7 jours')


def apply_injuries(rows):
    new = {c: [] for c in D['teams']}
    for row in rows:
        parts = [p.strip() for p in row.split('|')]
        if len(parts) != 5 or parts[0] not in new or parts[2] not in ('out', 'q', 'p', 'gone'):
            die(f'[injuries] ligne illisible : {row[:90]}')
        c, full, status, note, back = parts
        if back != '-':
            day(back)
        name = short_name(full, D['players'][c]) or full
        new[c].append([name, status, note, None if back == '-' else back])
    for c in new:  # un joueur parti reste signalé tant qu'il figure encore dans l'effectif affiché
        shown = {p['n'] for p in D['players'][c]}
        new[c] += [e for e in D['inj'][c] if e[1] == 'gone' and e[0] in shown and all(x[0] != e[0] for x in new[c])]
    before, after = sum(map(len, D['inj'].values())), sum(map(len, new.values()))
    if after < before * 0.5:
        die(f'[injuries] {after} lignes contre {before} avant : liste sans doute incomplète')
    for c in new:
        if {(e[0], e[1]) for e in new[c]} != {(e[0], e[1]) for e in D['inj'][c]}:
            for m in D['matches']:
                if m['res'] is None and c in (m['away'], m['home']) and m['date'] == TODAY.isoformat():
                    m['review'] = c
    D['inj'] = new
    D['meta']['injuries'] = NOW.date().isoformat()
    print(f'blessures : {after} lignes (avant : {before})')


def apply_players(rows):
    teams = {c: [] for c in D['teams']}
    for row in rows:
        t = row.split()
        i = next((k for k in range(2, len(t) - 1) if t[k] in teams and t[k + 1].isdigit()), None)
        if i is None or len(t) - i - 1 < 28:
            die(f'[players] ligne illisible : {row[:90]}')
        v = t[i + 1:]
        num = lambda k: float(v[k].replace(',', ''))
        if abs(num(5) - (2 * num(6) + num(9) + num(12))) > 0.35 or abs(num(17) - (num(15) + num(16))) > 0.25:
            die(f'[players] chiffres incohérents, ligne mal recopiée ? : {row[:90]}')
        teams[t[i]].append(dict(full=' '.join(t[1:i]), gp=int(num(1)), min=num(4), pts=num(5), fg=f'{v[6]}/{v[7]}', tp=f'{v[9]}/{v[10]}', ft=f'{v[12]}/{v[13]}',
                                reb=num(17), ast=num(18), stl=num(20), blk=num(21), pm=num(len(v) - 1)))
    total = sum(map(len, teams.values()))
    if total < 300 or not all(teams.values()):
        die(f'[players] {total} joueurs : tableau incomplet')
    for c, ps in teams.items():
        ps.sort(key=lambda p: -p['min'])
        keep = [p for k, p in enumerate(ps) if k < 10 or p['min'] >= 8][:14]
        out, used = [], set()
        for p in keep:
            name = short_name(p['full'], D['players'][c])
            if not name or name in used:
                last = re.sub(r'\s+(Jr\.|Sr\.|II|III|IV|V)$', '', p['full']).split()[-1]
                name = p['full'] if last in used else last
            used.add(name)
            q = {k: p[k] for k in ('gp', 'min', 'pts', 'reb', 'ast', 'fg', 'tp', 'ft', 'pm')}
            if p['blk'] >= 2:
                q['x'] = f'{p["blk"]}blk'
            elif p['stl'] >= 2:
                q['x'] = f'{p["stl"]}stl'
            out.append({'n': name, **q})
        D['players'][c] = out
    D['meta']['players'] = D['meta']['through']
    print(f'joueurs : {total} lignes lues, effectifs mis à jour')


def apply_odds(rows):
    for row in rows:
        away, home, p = row.split()
        for m in D['matches']:
            if (m['away'], m['home']) == (away, home) and m['res'] is None and m['date'] == TODAY.isoformat():
                m['pAway'] = float(p.replace(',', '.').rstrip('%'))


# ---------------------------------------------------------------- calculs dérivés

def pct(c):
    w, l = map(int, D['teams'][c]['season'].split('-'))
    return w / (w + l)


def fr(x):
    return f'{x:.1f}'.replace('.', ',')


def city(c):
    return CITY[c].replace('La Nouvelle', 'la Nouvelle')


def to_city(c):
    return 'aux ' + CITY[c][4:] if CITY[c].startswith('les ') else 'à ' + city(c)


def estimate(a, h):
    A, H = D['teams'][a], D['teams'][h]
    pace = (A['pace'] + H['pace']) / 2
    return {'away': round((A['ORtg'] + H['DRtg']) / 2 * pace / 100 - 1.25, 1),
            'home': round((H['ORtg'] + A['DRtg']) / 2 * pace / 100 + 1.25, 1)}


def shot_text(a, h):
    A, H = D['stats'][a], D['stats'][h]
    diff = H['tpm'] - A['tpm']
    if abs(diff) < 0.5:
        first = f"À 3 points, les deux équipes réussissent à peu près autant de paniers ({fr(A['tpm'])} contre {fr(H['tpm'])} par match)."
    else:
        more, less = (h, a) if diff > 0 else (a, h)
        first = (f"À 3 points, avantage {to_city(more)} : {fr(D['stats'][more]['tpm'])} paniers réussis par match contre "
                 f"{fr(D['stats'][less]['tpm'])}, soit environ {round(abs(diff) * 3)} points d'écart dans ce secteur.")
    return (f"{first} À 2 points : {fr(A['p2p'])} % de réussite pour {city(a)}, {fr(H['p2p'])} % pour {city(h)}. "
            f"Aux lancers francs : {fr(A['ftm'])} réussis par match pour {city(a)}, {fr(H['ftm'])} pour {city(h)}.")


def played_on(c, date):
    return any(season_date(g['date']) == date for g in D['games'][c]) or any(m['date'] == date.isoformat() and c in (m['away'], m['home']) for m in D['matches'])


def derive():
    for c, gs in D['games'].items():
        n = len(gs)
        s = {k: sum(g[k] for g in gs) / n for k in ('pts', 'opts', 'pm', 'fgm', 'fga', 'tpm', 'tpa', 'ftm', 'fta', 'oreb', 'dreb', 'ast', 'stl', 'blk', 'tov')}
        s['p2m'], s['p2a'] = s['fgm'] - s['tpm'], s['fga'] - s['tpa']
        s['p2p'], s['tpp'], s['ftp'] = 100 * s['p2m'] / s['p2a'], 100 * s['tpm'] / s['tpa'], 100 * s['ftm'] / s['fta']
        s['fgp'] = 100 * s['fgm'] / s['fga']
        s['w'] = sum(g['win'] for g in gs)
        s['l'] = n - s['w']
        k = 0
        for g in gs:
            if g['win'] != gs[0]['win']:
                break
            k += 1
        s['streak'] = ('W' if gs[0]['win'] else 'L') + str(k)
        s['home'] = [sum(g['win'] for g in gs if g['home']), sum((not g['win']) for g in gs if g['home'])]
        s['away'] = [sum(g['win'] for g in gs if not g['home']), sum((not g['win']) for g in gs if not g['home'])]
        rates = [100 * g['tpm'] / g['tpa'] for g in gs]
        s['tpr'] = [round(min(rates)), round(max(rates))]
        D['stats'][c] = s
    for k in ('E', 'W'):
        D['conf'][k] = sorted(D['conf'][k], key=lambda c: -pct(c))
    T, S = D['teams'], D['stats']
    metrics = {'ORtg': ({c: T[c]['ORtg'] for c in T}, True), 'DRtg': ({c: T[c]['DRtg'] for c in T}, False),
               'tpp': ({c: round(S[c]['tpp'], 1) for c in T}, True), 'p2p': ({c: round(S[c]['p2p'], 1) for c in T}, True),
               'OREBp': ({c: T[c]['OREBp'] for c in T}, True), 'TOVp': ({c: T[c]['TOVp'] for c in T}, False)}
    D['ranks'] = {c: {k: 1 + sum((w > v[c]) if high else (w < v[c]) for w in v.values()) for k, (v, high) in metrics.items()} for c in T}

    keep = []
    for m in D['matches']:
        age = (TODAY - day(m['date'])).days
        if m['res'] is not None and age <= 2:
            keep.append(m)
        elif m['res'] is None and -6 <= age <= 3:
            keep.append(m)
        elif m['res'] is None and age > 3:
            WARNINGS.append(f'{m["id"]} retiré : aucun résultat trouvé (reporté ?)')
    D['matches'] = sorted(keep, key=lambda m: (m['ts'], m['id']))
    for m in D['matches']:
        if m['res'] is None:
            m['est'] = estimate(m['away'], m['home'])
            m['shots'] = shot_text(m['away'], m['home'])
        if m['tags'] is None:
            tired = [c for c in (m['away'], m['home']) if played_on(c, day(m['date']) - dt.timedelta(days=1))]
            m['tags'] = ['Les deux au 2e soir de suite'] if len(tired) == 2 else [f'{CITY[c][0].upper() + CITY[c][1:]} : 2e soir de suite' for c in tired]
    dates = sorted({m['date'] for m in D['matches']})
    D['nights'] = [f"{'1er' if day(x).day == 1 else day(x).day} {MONTHS[day(x).month]}" for x in dates]
    for m in D['matches']:
        m['d'] = dates.index(m['date'])
    D['history'].sort(key=lambda h: (h['date'], h['away']))


# ---------------------------------------------------------------- textes

def upcoming():
    return [m for m in D['matches'] if m['res'] is None and dt.datetime.fromisoformat(m['ts']) > NOW]


def required(m):
    return not m['pick'] or (m['date'] == TODAY.isoformat() and m['written'] != STAMP)


def stale_teams():
    return [c for c, gs in D['games'].items() if D['teamDate'][c] < season_date(gs[0]['date']).isoformat()]


def team_lines(c, with_players=True):
    t, s, r = D['teams'][c], D['stats'][c], D['ranks'][c]
    place = next(f'{D["conf"][k].index(c) + 1}e {"Est" if k == "E" else "Ouest"}' for k in ('E', 'W') if c in D['conf'][k])
    last = ', '.join(f"{'V' if g['win'] else 'D'} {'vs' if g['home'] else '@'} {g['opp']} {g['pts']}-{g['opts']}" for g in D['games'][c][:4])
    out = [f"{t['nick']} ({c}, {place}, {t['season']}) 10 derniers {s['w']}-{s['l']}, série {s['streak']}, dom {s['home'][0]}-{s['home'][1]}, ext {s['away'][0]}-{s['away'][1]}",
           f"  marqués {s['pts']:.1f} / encaissés {s['opts']:.1f}, attaque {t['ORtg']} ({r['ORtg']}e), défense {t['DRtg']} ({r['DRtg']}e), rythme {t['pace']}",
           f"  2 pts {s['p2m']:.1f}/{s['p2a']:.1f} ({s['p2p']:.1f} %), 3 pts {s['tpm']:.1f}/{s['tpa']:.1f} ({s['tpp']:.1f} %), LF {s['ftm']:.1f}/{s['fta']:.1f}, reb off {s['oreb']:.1f}, balles perdues {s['tov']:.1f}",
           f"  derniers : {last}"]
    if D['inj'][c]:
        out.append('  absents : ' + ' ; '.join(f'{n} [{st}] {note}' + (f' (retour {short(back)})' if back else '') for n, st, note, back in D['inj'][c]))
    if with_players:
        gone = {e[0] for e in D['inj'][c] if e[1] in ('out', 'gone')}
        best = sorted((p for p in D['players'][c] if p['n'] not in gone), key=lambda p: -p['pts'])[:6]
        out.append(f"  joueurs disponibles (moyennes au {short(D['meta']['players'])}) : " + ', '.join(f"{p['n']} {p['pts']} pts ({p['gp']}/10)" for p in best))
    return '\n'.join(out)


def brief():
    todo = [m for m in upcoming() if required(m) or m.get('review')]
    must = sum(required(m) for m in todo)
    sample = next((m for m in D['matches'] if m['pick'] and len(m['keys']) >= 2), None)
    if sample:
        print('=== EXEMPLE DE TON ET DE LONGUEUR (une analyse existante) ===')
        print(json.dumps({k: sample[k] for k in ('pick', 'conf', 'title', 'lead', 'keys', 'swing', 'opinion')}, ensure_ascii=False))
        print()
    print(f'=== MATCHS : {must} analyses à écrire, {len(todo) - must} à revoir (blessures modifiées) ===')
    for m in todo:
        a, h = m['away'], m['home']
        kind = 'REQUIS' if required(m) else f'À REVOIR si le choix ou le texte ne tient plus ({m["review"]})'
        extra = f" ; fournisseur {a} {m['pAway']} %" if m['pAway'] is not None else ''
        print(f"\n## {m['id']} [{kind}] {m['day']} {m['time']} : {a} chez {h} {m['tags']}")
        print(f"  calcul brut : {a} {m['est']['away']} - {m['est']['home']} {h}{extra}")
        if m['pick']:
            print(f"  texte du {m['written']} : choix {m['pick']} ({m['conf']}) | {m['title']} | {m['lead']} | {m['opinion']}")
    stale = stale_teams()
    teams = sorted({c for m in todo for c in (m['away'], m['home'])} | set(stale))
    print(f'\n=== ÉQUIPES : {len(teams)} fiches ; {len(stale)} textes à réécrire (marqués REQUIS) ===')
    for c in teams:
        print(f"\n## {c}{' [TEXTE REQUIS]' if c in stale else ''}\n{team_lines(c)}")
        if c in stale:
            print(f"  ancien texte : {D['teamText'][c]}")
    if not todo and not stale:
        print('Aucun texte à écrire.')


def apply_texts(path):
    data = json.load(open(path, encoding='utf-8'))
    by_id = {m['id']: m for m in upcoming()}
    n = 0
    for mid, t in data.get('matches', {}).items():
        m = by_id.get(mid)
        if not m:
            die(f'{mid} : match inconnu, commencé ou terminé (un choix ne se change plus après le coup d’envoi)')
        missing = [k for k in ('pick', 'conf', 'title', 'lead', 'keys', 'swing', 'opinion') if not t.get(k)]
        if missing or t['pick'] not in (m['away'], m['home']) or t['conf'] not in CONF or not isinstance(t['keys'], list) or len(t['keys']) < 2:
            die(f'{mid} : champs manquants ou invalides {missing}')
        m.update({k: t[k] for k in ('pick', 'conf', 'title', 'lead', 'keys', 'swing', 'opinion')})
        m['written'], m['basis'] = STAMP, short(D['meta']['through'])
        m.pop('review', None)
        n += 1
    for c, text in data.get('teams', {}).items():
        if c not in D['teams'] or len(text) < 40:
            die(f'texte d’équipe invalide : {c}')
        D['teamText'][c] = text
        D['teamDate'][c] = D['meta']['through']
    print(f'textes : {n} analyses, {len(data.get("teams", {}))} équipes')


def check():
    for c, gs in D['games'].items():
        if len(gs) != 10 or any(g['pts'] != 2 * g['fgm'] + g['tpm'] + g['ftm'] for g in gs):
            ERRORS.append(f'journal {c} incohérent')
    ids = [m['id'] for m in D['matches']]
    if len(ids) != len(set(ids)):
        ERRORS.append('identifiants de matchs en double')
    for m in upcoming():
        if not m['pick'] or m['pick'] not in (m['away'], m['home']) or m['conf'] not in CONF or not m['lead'] or len(m['keys']) < 2:
            ERRORS.append(f'{m["id"]} sans analyse')
        elif required(m):
            WARNINGS.append(f'{m["id"]} : analyse de ce soir non réécrite (texte du {m["written"]})')
    if not upcoming():
        ERRORS.append('aucun match à venir : ajoute le calendrier')
    elif max(m['date'] for m in D['matches']) < (TODAY + dt.timedelta(days=4)).isoformat():
        WARNINGS.append('moins de 5 jours de calendrier')
    for c in stale_teams():
        WARNINGS.append(f'texte de {c} antérieur à son dernier match')
    if (TODAY - day(D['meta']['through'])).days > 3:
        WARNINGS.append(f'derniers résultats au {short(D["meta"]["through"])}')
    ok = sum(h['ok'] for h in D['history'])
    print(f'contrôle : {len(ERRORS)} erreur(s), {len(WARNINGS)} avertissement(s)')
    print(f'bilan des pronostics : {ok} sur {len(D["history"])}')
    print(f'résultats arrêtés au {short(D["meta"]["through"])}, {len(upcoming())} matchs à venir, {os.path.getsize("data.json")} octets')


def main():
    cmd = sys.argv[1] if len(sys.argv) > 1 else ''
    if cmd not in ('facts', 'brief', 'texts', 'check') or (cmd in ('facts', 'texts') and len(sys.argv) < 3):
        print(__doc__)
        sys.exit(2)
    load()
    if cmd == 'facts':
        s = sections(sys.argv[2])
        steps = (('results', apply_results), ('players', apply_players), ('advanced', apply_advanced), ('schedule', apply_schedule), ('injuries', apply_injuries), ('odds', apply_odds))
        for name, fn in steps:
            if name in s:
                fn(s[name])
        derive()
        save()
    elif cmd == 'brief':
        derive()
        brief()
    elif cmd == 'texts':
        apply_texts(sys.argv[2])
        derive()
        save()
    else:
        check()
    for w in WARNINGS:
        print('attention :', w)
    for e in ERRORS:
        print('ERREUR :', e)
    sys.exit(1 if ERRORS else 0)


if __name__ == '__main__':
    main()
