#!/usr/bin/env python3
"""Mise à jour de ligue1.json, la partie foot de « Avant-Match ».

Se lance dans un dossier contenant ligue1.json :
  python3 foot.py sync [fichier.csv]   télécharge la feuille de la saison et applique résultats et statistiques
  python3 foot.py facts facts.txt      calendrier, probabilités, absents, buteurs, résultats de secours
  python3 foot.py brief                chiffres utiles pour écrire les textes demandés
  python3 foot.py texts texts.json     insère les analyses et les textes de club
  python3 foot.py check                contrôle final (code de sortie 0 = publiable)

Codes des clubs : ANG AUX STB HAC MAN RCL LIL FCL OL OLM ASM NIC PAR PSG REN RCS TFC EST

facts.txt contient des sections, toutes facultatives (« | » sépare les champs) :
  [fixtures]  journée | 2027-01-02 17:00 | DOM | EXT | p_dom | p_nul | p_ext
              heures de Paris ; « - » à la place de l'heure si elle n'est pas fixée ;
              les trois probabilités du fournisseur de données sont facultatives
  [absences]  CODE | Joueur | out|susp|q|back | raison courte en français
              remplace la liste des clubs cités ; « CODE | - » vide la liste d'un club
  [scorers]   CODE | Joueur | buts | penalties     (liste complète : elle remplace l'ancienne)
  [results]   2027-01-02 | DOM | EXT | buts_dom | buts_ext   (seulement si la feuille de saison tarde)
  [meta]      absences = 2026-12-31 ; scorers = 2026-12-13 ; auto = texte affiché en bas de page

texts.json (toutes les clés sont facultatives) :
  {"matches": {"stb-olm": {"pick": "OLM", "p": 46, "why": ["classement", "forme"], "title": "...",
                           "lead": "...", "keys": ["...", "...", "..."], "swing": "...", "opinion": "..."}},
   "teams": {"PSG": "..."},
   "reviews": {"<id d'un match jugé>": "ce qui s'est passé et ce que j'en retiens"},
   "rules": [{"text": "...", "cases": ["<id>", ...]}]}
  pick : code d'un des deux clubs, ou "N" pour le match nul.
  p : probabilité (34 à 90) de l'issue choisie ; la confiance en découle.
  why : 1 à 3 raisons parmi classement, forme, attaque, defense, domicile, exterieur, absences, efficacite.
  rules : la liste complète (6 au plus) ; une règle nouvelle demande 30 matchs jugés et 5 cas.

Chaque choix est figé au coup d'envoi (probabilité, raisons, absents, classement). Au résultat, une
cause probable est calculée : carton rouge, absence apparue après le choix, efficacité devant le but,
match serré, ou rien de tout cela (choix solide ou erreur de jugement).

Variable FOOT_NOW ou NBA_NOW (date ISO) : remplace l'heure courante, pour les essais.
"""
import csv
import datetime as dt
import io
import json
import math
import os
import re
import sys
import urllib.request
from zoneinfo import ZoneInfo

PARIS = ZoneInfo('Europe/Paris')
_now = os.environ.get('FOOT_NOW') or os.environ.get('NBA_NOW')
NOW = dt.datetime.fromisoformat(_now) if _now else dt.datetime.now(PARIS)
NOW = NOW.replace(tzinfo=PARIS) if NOW.tzinfo is None else NOW.astimezone(PARIS)
STAMP = f'{NOW:%d/%m}'
DAYS = ['Lun.', 'Mar.', 'Mer.', 'Jeu.', 'Ven.', 'Sam.', 'Dim.']
CSV_URL = 'https://raw.githubusercontent.com/datasets/football-datasets/master/datasets/ligue-1/season-2627.csv'
FILE = 'ligue1.json'

# nom complet, nom court, couleur principale, liseré, couleur du texte posé dessus, nom dans la feuille CSV
CLUBS = {
    'ANG': ('Angers SCO', 'Angers', '#17171a', '#ffffff', '#ffffff', 'Angers'),
    'AUX': ('AJ Auxerre', 'Auxerre', '#1257a8', '#ffffff', '#ffffff', 'Auxerre'),
    'STB': ('Stade Brestois', 'Brest', '#c8102e', '#ffffff', '#ffffff', 'Brest'),
    'HAC': ('Le Havre AC', 'Le Havre', '#8ecbee', '#0d2252', '#0d2252', 'Le Havre'),
    'MAN': ('Le Mans FC', 'Le Mans', '#f4c300', '#b30f22', '#2a1500', 'Le Mans'),
    'RCL': ('RC Lens', 'Lens', '#c4001f', '#ffd21f', '#ffffff', 'Lens'),
    'LIL': ('LOSC Lille', 'Lille', '#d11224', '#14214a', '#ffffff', 'Lille'),
    'FCL': ('FC Lorient', 'Lorient', '#f36b12', '#111111', '#1c0c00', 'Lorient'),
    'OL': ('Olympique Lyonnais', 'Lyon', '#14387f', '#da1a32', '#ffffff', 'Lyon'),
    'OLM': ('Olympique de Marseille', 'Marseille', '#39b5e6', '#ffffff', '#052238', 'Marseille'),
    'ASM': ('AS Monaco', 'Monaco', '#d8112b', '#ffffff', '#ffffff', 'Monaco'),
    'NIC': ('OGC Nice', 'Nice', '#a80f19', '#111111', '#ffffff', 'Nice'),
    'PAR': ('Paris FC', 'Paris FC', '#1b2a6b', '#8fd2f5', '#ffffff', 'Paris FC'),
    'PSG': ('Paris Saint-Germain', 'PSG', '#051b45', '#da291c', '#ffffff', 'Paris SG'),
    'REN': ('Stade Rennais', 'Rennes', '#1a1718', '#e13327', '#ffffff', 'Rennes'),
    'RCS': ('RC Strasbourg', 'Strasbourg', '#0a6fc2', '#ffffff', '#ffffff', 'Strasbourg'),
    'TFC': ('Toulouse FC', 'Toulouse', '#56277d', '#ffffff', '#ffffff', 'Toulouse'),
    'EST': ('ESTAC Troyes', 'Troyes', '#1d3f94', '#ffffff', '#ffffff', 'Troyes'),
}
CSV_CODE = {v[5]: k for k, v in CLUBS.items()}
# Zones du classement de la saison 2026-2027 (la Coupe de France peut déplacer les places européennes)
ZONES = [[1, 3, 'c1', 'Ligue des champions'], [4, 4, 'c1q', 'Ligue des champions, tour de qualification'],
         [5, 5, 'c3', 'Ligue Europa'], [6, 6, 'c4', 'Ligue Conférence, barrage'],
         [16, 16, 'po', 'Barrage de relégation'], [17, 18, 'down', 'Relégation']]
# Retraits de points décidés hors du terrain
PENALTIES = {'OLM': [-1, 'point retiré par la DNCG le 17 décembre']}
# id, date, heure, dom, ext, buts, mi-temps, tirs, cadrés, fautes, corners, jaunes, rouges
FIELDS = ('d', 'h', 'a', 'hg', 'ag', 'hh', 'ha', 'hs', 'as', 'hst', 'ast', 'hf', 'af', 'hc', 'ac', 'hy', 'ay', 'hr', 'ar')
CSV_FIELDS = ('FTHG', 'FTAG', 'HTHG', 'HTAG', 'HS', 'AS', 'HST', 'AST', 'HF', 'AF', 'HC', 'AC', 'HY', 'AY', 'HR', 'AR')
WHY = {'classement', 'forme', 'attaque', 'defense', 'domicile', 'exterieur', 'absences', 'efficacite'}
MIN_GRADED, MIN_CASES, MAX_RULES = 30, 5, 6
ERRORS, WARNINGS = [], []
D = None


def die(msg):
    print('ERREUR :', msg)
    sys.exit(1)


def blank():
    return {'meta': {'league': 'Ligue 1', 'season': '2026-2027', 'updated': '', 'through': '', 'absences': '', 'scorers': '',
                     'auto': None, 'zones': ZONES, 'penalties': PENALTIES},
            'results': [], 'scorers': {}, 'abs': {}, 'matches': [], 'teamText': {}, 'teamDate': {}, 'history': [], 'rules': []}


def load(create=False):
    global D
    if not os.path.exists(FILE):
        if not create:
            die(f'{FILE} introuvable dans ce dossier.')
        D = blank()
        return
    D = json.load(open(FILE, encoding='utf-8'))
    if 'results' not in D or 'meta' not in D:
        die(f'{FILE} n’a pas le format attendu.')


def save():
    derive()
    D['meta']['updated'] = NOW.replace(microsecond=0).isoformat()
    D['meta']['zones'], D['meta']['penalties'] = ZONES, PENALTIES
    text = json.dumps(D, ensure_ascii=False, separators=(',', ':'))
    with open(FILE, 'w', encoding='utf-8') as fh:
        fh.write(text + '\n')
    print(f'{FILE} écrit ({len(text.encode())} octets).')


def code(s, where):
    s = s.strip().upper()
    if s not in CLUBS:
        die(f'{where} : club inconnu « {s} ». Codes admis : {" ".join(CLUBS)}')
    return s


def short(c):
    return CLUBS[c][1]


def fr(x, d=1):
    return f'{x:.{d}f}'.replace('.', ',')


def R(row):
    return dict(zip(FIELDS, row))


# ---------- chiffres calculés ----------

def games_of(c):
    out = []
    for row in D['results']:
        r = R(row)
        if c not in (r['h'], r['a']):
            continue
        home = r['h'] == c
        me, you = ('h', 'a') if home else ('a', 'h')
        g = {'date': r['d'], 'opp': r['a'] if home else r['h'], 'home': home,
             'gf': r[me + 'g'], 'ga': r[you + 'g']}
        if r['hs'] is not None:
            g.update(s=r[me + 's'], sa=r[you + 's'], st=r[me + 'st'], sta=r[you + 'st'], cor=r[me + 'c'], cora=r[you + 'c'],
                     fo=r[me + 'f'], y=r[me + 'y'], r=r[me + 'r'])
        out.append(g)
    out.sort(key=lambda g: g['date'], reverse=True)
    return out


def record(games):
    w = sum(g['gf'] > g['ga'] for g in games)
    n = sum(g['gf'] == g['ga'] for g in games)
    return {'j': len(games), 'g': w, 'n': n, 'p': len(games) - w - n,
            'bp': sum(g['gf'] for g in games), 'bc': sum(g['ga'] for g in games)}


def averages(games):
    """Moyennes par match ; les statistiques détaillées ne comptent que les matchs qui les ont."""
    n = len(games)
    if not n:
        return {}
    full = [g for g in games if 's' in g]
    mean = lambda key, l: round(sum(g[key] for g in l) / len(l), 2) if l else None
    out = {'n': n, 'gf': mean('gf', games), 'ga': mean('ga', games),
           'cs': sum(g['ga'] == 0 for g in games), 'blank': sum(g['gf'] == 0 for g in games),
           'w': sum(g['gf'] > g['ga'] for g in games), 'd': sum(g['gf'] == g['ga'] for g in games),
           'l': sum(g['gf'] < g['ga'] for g in games), 'nstats': len(full)}
    for key in ('s', 'sa', 'st', 'sta', 'cor', 'cora', 'fo'):
        out[key] = mean(key, full)
    out['y'] = mean('y', full)
    out['r'] = sum(g['r'] for g in full)
    sot, sota = sum(g['st'] for g in full), sum(g['sta'] for g in full)
    out['conv'] = round(100 * sum(g['gf'] for g in full) / sot, 1) if sot else None
    out['stop'] = round(100 * (1 - sum(g['ga'] for g in full) / sota), 1) if sota else None
    return out


def runs(games):
    """Séries en cours, sur toute la saison (liste du plus récent au plus ancien)."""
    def length(ok):
        n = 0
        for g in games:
            if not ok(g):
                break
            n += 1
        return n
    return {'w': length(lambda g: g['gf'] > g['ga']), 'l': length(lambda g: g['gf'] < g['ga']),
            'unbeaten': length(lambda g: g['gf'] >= g['ga']), 'winless': length(lambda g: g['gf'] <= g['ga'])}


def derive():
    """Recalcule tout ce qui découle des résultats : classement, bilans, moyennes, rangs."""
    clubs = {}
    games = {c: games_of(c) for c in CLUBS}
    for c, (name, nick, bg, trim, ink, _) in CLUBS.items():
        g = games[c]
        rec = record(g)
        pen = PENALTIES.get(c, [0])[0]
        clubs[c] = {'name': name, 'nick': nick, 'colors': [bg, trim, ink], **rec,
                    'pts': 3 * rec['g'] + rec['n'] + pen, 'pen': pen,
                    'home': record([x for x in g if x['home']]), 'away': record([x for x in g if not x['home']]),
                    'l10': averages(g[:10]), 'run': runs(g)}
    order = sorted(CLUBS, key=lambda c: (-clubs[c]['pts'], -(clubs[c]['bp'] - clubs[c]['bc']), -clubs[c]['bp'], clubs[c]['name']))
    for i, c in enumerate(order):
        clubs[c]['pos'] = i + 1
    # rang de chaque club (1 = meilleur) sur les moyennes des 10 derniers matchs
    for key, high in (('gf', True), ('ga', False), ('st', True), ('sta', False), ('conv', True), ('cor', True)):
        vals = {c: clubs[c]['l10'].get(key) for c in CLUBS}
        known = sorted((v for v in vals.values() if v is not None), reverse=high)
        for c, v in vals.items():
            clubs[c].setdefault('ranks', {})[key] = known.index(v) + 1 if v is not None else None
    D['clubs'], D['table'] = clubs, order
    D['games'] = {c: games[c][:10] for c in CLUBS}
    D['meta']['through'] = max((r[0] for r in D['results']), default='')
    upcoming = [m for m in D['matches'] if m['res'] is None and not started(m)]
    D['meta']['round'] = min((m['round'] for m in upcoming), default=None)
    for m in D['matches']:
        if m['res'] is None and not started(m):
            m['raw'] = raw_model(m['home'], m['away'])
            m['shots'] = shots_text(m['home'], m['away'])


def league_goals():
    n = len(D['results'])
    if not n:
        return 1.5, 1.2
    return sum(r[3] for r in D['results']) / n, sum(r[4] for r in D['results']) / n


def raw_model(h, a, k=4):
    """Calcul brut : deux lois de Poisson sur les buts, ramenées vers la moyenne (saison courte)."""
    home_avg, away_avg = league_goals()
    avg = (home_avg + away_avg) / 2

    def rate(c, key):
        rec = record(games_of(c))
        return ((rec[key] + k * avg) / (rec['j'] + k)) / avg

    lh = home_avg * rate(h, 'bp') * rate(a, 'bc')
    la = away_avg * rate(a, 'bp') * rate(h, 'bc')
    pois = lambda l, x: math.exp(-l) * l ** x / math.factorial(x)
    ph = pd = pa = 0.0
    for i in range(11):
        for j in range(11):
            p = pois(lh, i) * pois(la, j)
            if i > j:
                ph += p
            elif i == j:
                pd += p
            else:
                pa += p
    total = ph + pd + pa
    ph, pd = round(100 * ph / total), round(100 * pd / total)
    return {'lh': round(lh, 2), 'la': round(la, 2), 'p': [ph, pd, 100 - ph - pd]}


def shots_text(h, a):
    x, y = averages(games_of(h)[:10]), averages(games_of(a)[:10])
    if not x.get('nstats') or not y.get('nstats'):
        return ''
    return (f'Tirs cadrés par match : {short(h)} {fr(x["st"])}, {short(a)} {fr(y["st"])}. '
            f'Sur 10 tirs cadrés, {short(h)} marque {fr(x["conv"] / 10)} fois et {short(a)} {fr(y["conv"] / 10)}. '
            f'En défense, {short(h)} concède {fr(x["sta"])} tirs cadrés par match, {short(a)} {fr(y["sta"])}.')


# ---------- sync ----------

def cmd_sync(path=None):
    load(create=True)
    try:
        if path:
            text = open(path, encoding='utf-8-sig').read()
        else:
            with urllib.request.urlopen(CSV_URL, timeout=30) as r:
                text = r.read().decode('utf-8-sig')
    except Exception as e:  # la feuille n'est pas indispensable : [results] peut dépanner
        print('ATTENTION : feuille de saison non lue :', e)
        return
    rows, unknown = [], set()
    for r in csv.DictReader(io.StringIO(text)):
        if not (r.get('FTHG') or '').strip():
            continue
        h, a = CSV_CODE.get(r['HomeTeam']), CSV_CODE.get(r['AwayTeam'])
        if not h or not a:
            unknown.update(n for n in (r['HomeTeam'], r['AwayTeam']) if n not in CSV_CODE)
            continue
        vals = [int(r[k]) if (r.get(k) or '').strip() else None for k in CSV_FIELDS]
        rows.append([r['Date'], h, a] + vals)
    if unknown:
        die('noms de clubs inconnus dans la feuille : ' + ', '.join(sorted(unknown)))
    old_full = [r for r in D['results'] if r[7] is not None]
    if len(rows) < len(old_full):
        die(f'la feuille contient {len(rows)} matchs, moins que les {len(old_full)} déjà connus : rien n’est changé.')
    seen = {(r[1], r[2]) for r in rows}
    manual = [r for r in D['results'] if r[7] is None and (r[1], r[2]) not in seen]
    D['results'] = sorted(rows + manual, key=lambda r: (r[0], r[1]))
    derive()
    grade()
    print(f'{len(rows)} matchs dans la feuille, {len(manual)} résultats saisis à la main en attente.')
    save()


# ---------- facts ----------

def sections(path):
    out, cur = {}, None
    for line in open(path, encoding='utf-8'):
        line = line.strip()
        m = re.fullmatch(r'\[(\w+)\]', line)
        if m:
            cur = m.group(1)
            out[cur] = []
        elif line and not line.startswith('#'):
            if cur is None:
                die('facts : une ligne précède la première section.')
            out[cur].append([x.strip() for x in line.split('|')])
    return out


def cmd_facts(path):
    load(create=True)
    S = sections(path)
    unknown = set(S) - {'fixtures', 'absences', 'scorers', 'results', 'meta'}
    if unknown:
        die('sections inconnues : ' + ', '.join(sorted(unknown)))
    for f in S.get('meta', []):
        k, _, v = f[0].partition('=')
        if k.strip() not in ('absences', 'scorers', 'auto'):
            die(f'[meta] : clé inconnue « {k.strip()} »')
        D['meta'][k.strip()] = v.strip() or None
    for f in S.get('results', []):
        d, h, a, hg, ag = f
        h, a = code(h, '[results]'), code(a, '[results]')
        dt.date.fromisoformat(d)
        if any(r[1] == h and r[2] == a for r in D['results']):
            continue
        D['results'].append([d, h, a, int(hg), int(ag)] + [None] * 14)
    D['results'].sort(key=lambda r: (r[0], r[1]))
    grade()  # avant les absences : une blessure survenue pendant le match ne doit pas compter
    by_id = {m['id']: m for m in D['matches']}
    for f in S.get('fixtures', []):
        if len(f) not in (4, 7):
            die(f'[fixtures] : 4 ou 7 champs attendus : {" | ".join(f)}')
        rnd, when, h, a = int(f[0]), f[1], code(f[2], '[fixtures]'), code(f[3], '[fixtures]')
        date, _, time = when.partition(' ')
        day = dt.date.fromisoformat(date)
        time = None if time.strip() in ('', '-') else time.strip()
        ts = dt.datetime.fromisoformat(f'{date}T{time or "23:00"}').replace(tzinfo=PARIS)
        mid = f'{h}-{a}'.lower()
        m = by_id.get(mid)
        if m is None:
            m = {'id': mid, 'home': h, 'away': a, 'prov': None, 'pick': None, 'res': None}
            D['matches'].append(m)
            by_id[mid] = m
        elif m['res'] is not None or started(m):
            continue
        m.update(round=rnd, date=date, time=time, ts=ts.isoformat(), day=f'{DAYS[day.weekday()]} {day:%d/%m}')
        if len(f) == 7 and '-' not in f[4:]:
            p = [float(x.replace(',', '.')) for x in f[4:]]
            if not 98 <= sum(p) <= 102:
                die(f'[fixtures] {mid} : les probabilités font {sum(p)} %.')
            m['prov'] = p
    listed = {}
    for f in S.get('absences', []):
        c = code(f[0], '[absences]')
        listed.setdefault(c, [])
        if f[1] == '-':
            continue
        if len(f) != 4 or f[2] not in ('out', 'susp', 'q', 'back'):
            die(f'[absences] : « CODE | Joueur | out|susp|q|back | raison » attendu : {" | ".join(f)}')
        listed[c].append(f[1:])
    D['abs'].update(listed)
    if 'scorers' in S:
        sc = {}
        for f in S['scorers']:
            c = code(f[0], '[scorers]')
            sc.setdefault(c, []).append([f[1], int(f[2]), int(f[3]) if len(f) > 3 and f[3] else 0])
        for l in sc.values():
            l.sort(key=lambda x: (-x[1], x[0]))
        D['scorers'] = sc
    D['matches'].sort(key=lambda m: (m['ts'], m['id']))
    derive()
    grade()
    prune()
    save()


def started(m):
    return NOW >= dt.datetime.fromisoformat(m['ts'])


def prune():
    """Garde les affiches à venir et les trois dernières journées jouées.
    L'analyse de chaque match jugé est d'abord recopiée dans le bilan, pour la page Pronos."""
    judged = {h['id']: h for h in D['history']}
    for m in D['matches']:
        if m['id'] in judged:
            judged[m['id']].update({k: m[k] for k in ('ts', 'time', 'title', 'lead', 'opinion', 'keys', 'swing', 'written', 'basis') if m.get(k)})
    done = sorted({m['round'] for m in D['matches'] if m['res'] is not None})
    keep = set(done[-3:])
    D['matches'] = [m for m in D['matches'] if m['res'] is None or m['round'] in keep]


# ---------- jugement des pronostics ----------

def outcome(h, a, hg, ag):
    return h if hg > ag else a if ag > hg else 'N'


def cause(m, row, frozen=None):
    """Cause probable du résultat, vue depuis mon choix.
    frozen : absences nouvelles constatées au premier jugement (une blessure apprise ensuite ne compte pas)."""
    r = R(row)
    pick, ok = m['pick'], m['ok']
    snap = m.get('snap', {})
    if pick != 'N':
        side = 'h' if pick == m['home'] else 'a'
        opp = 'a' if side == 'h' else 'h'
        other = m['away'] if side == 'h' else m['home']
        watched = other if ok else pick
        if r['hr'] is not None and r[(opp if ok else side) + 'r'] > 0:
            return 'rouge', []
        before = set(snap.get('out', {}).get(watched, []))
        new = frozen if frozen is not None else [e[0] for e in D['abs'].get(watched, []) if e[1] in ('out', 'susp') and e[0] not in before]
        if new:
            return 'absence', new
        if r['hst'] is not None:
            gap = r[side + 'st'] - r[opp + 'st']
            if (ok and gap <= -2) or (not ok and gap >= 2):
                return 'efficacite', []
        margin = abs(r['hg'] - r['ag'])
        if margin == 0 or margin == 1:
            return 'serre', []
    else:
        if r['hr'] is not None and r['hr'] + r['ar'] > 0 and not ok:
            return 'rouge', []
        if not ok and r['hst'] is not None:
            won = 'h' if r['hg'] > r['ag'] else 'a'
            lost = 'a' if won == 'h' else 'h'
            if r[won + 'st'] <= r[lost + 'st']:
                return 'efficacite', []
        if abs(r['hg'] - r['ag']) == 1 and not ok:
            return 'serre', []
    return 'normal', []


def grade():
    results = {(r[1], r[2]): r for r in D['results']}
    done = {h['id']: h for h in D['history']}
    for m in D['matches']:
        row = results.get((m['home'], m['away']))
        if not row:
            continue
        m['res'] = [row[3], row[4]]
        if not m.get('pick') or 'snap' not in m:
            continue
        old, full = done.get(m['id']), row[9] is not None
        # déjà jugé : on ne revient dessus que si le score est corrigé ou si les tirs et cartons arrivent
        if old and [old['hs'], old['as']] == [row[3], row[4]] and (old.get('full') or not full):
            m['ok'], m['v'] = old['ok'], old['v']
            continue
        m['ok'] = m['pick'] == outcome(m['home'], m['away'], row[3], row[4])
        m['v'], absents = cause(m, row, old['abs'] if old else None)
        if old:
            old.update({'hs': row[3], 'as': row[4], 'ok': m['ok'], 'v': m['v'], 'full': full})
            continue
        snap = m['snap']
        prov = snap.get('prov')
        fav = None
        if prov:
            fav = [m['home'], 'N', m['away']][prov.index(max(prov))]
        best = min((m['home'], m['away']), key=lambda c: snap['pos'][c])
        D['history'].append({'id': m['id'], 'round': m['round'], 'date': row[0], 'home': m['home'], 'away': m['away'],
                             'hs': row[3], 'as': row[4], 'pick': m['pick'], 'p': m['p'], 'conf': m['conf'],
                             'why': m.get('why', []), 'ok': m['ok'], 'v': m['v'], 'abs': absents, 'note': '', 'full': full,
                             'best': best, 'fav': fav})
    D['history'].sort(key=lambda h: (h['date'], h['id']))


# ---------- brief et textes ----------

def upcoming(limit_days=10):
    end = NOW + dt.timedelta(days=limit_days)
    return [m for m in D['matches'] if m['res'] is None and not started(m) and dt.datetime.fromisoformat(m['ts']) <= end]


def stale_texts():
    """Clubs dont le texte date d'avant leur dernier match."""
    seen = D.get('teamDate', {})
    return [c for c in CLUBS if D['teamText'].get(c) and D['games'].get(c) and D['games'][c][0]['date'] > seen.get(c, '')]


def review_brief():
    """Bilan, règles et dossier des matchs jugés à commenter."""
    H = D['history']
    print('\nMON BILAN :')
    if not H:
        print('  aucun match jugé pour l’instant')
    else:
        ok = sum(h['ok'] for h in H)
        print(f'  {ok} sur {len(H)} ({100 * ok / len(H):.0f} %)')
        for level in ('forte', 'moyenne', 'faible'):
            l = [h for h in H if h['conf'] == level]
            if l:
                print(f'  confiance {level} : {sum(h["ok"] for h in l)} sur {len(l)}, annoncé en moyenne {sum(h["p"] for h in l) / len(l):.0f} %')
        for side, label in ((True, 'réussis'), (False, 'ratés')):
            count = {}
            for h in H:
                if h['ok'] == side:
                    count[h['v']] = count.get(h['v'], 0) + 1
            if count:
                print(f'  {label}, par cause : ' + ', '.join(f'{k} {v}' for k, v in sorted(count.items(), key=lambda x: -x[1])))
        favs = [h for h in H if h.get('fav')]
        if favs:
            hits = sum(h['fav'] == outcome(h['home'], h['away'], h['hs'], h['as']) for h in favs)
            print(f'  pour comparer, le favori du fournisseur : {hits} sur {len(favs)}')
    print('MES RÈGLES :')
    for r in D['rules']:
        print('  - ' + r['text'])
    if not D['rules']:
        print(f'  aucune (une règle nouvelle demande {MIN_GRADED} matchs jugés et {MIN_CASES} cas)')
    pending = [h for h in H if not h.get('note')]
    print(f'BILANS À COMMENTER ({len(pending)}) :')
    results = {(r[1], r[2]): R(r) for r in D['results']}
    for h in pending:
        r = results.get((h['home'], h['away']))
        stats = ''
        if r and r['hs'] is not None:
            stats = f' | tirs {r["hs"]}-{r["as"]}, cadrés {r["hst"]}-{r["ast"]}, corners {r["hc"]}-{r["ac"]}, rouges {r["hr"]}-{r["ar"]}'
        print(f'  {h["id"]} : {h["home"]} {h["hs"]}-{h["as"]} {h["away"]} | choix {h["pick"]} à {h["p"]} % ({h["conf"]}), '
              f'raisons {", ".join(h["why"]) or "-"} | {"réussi" if h["ok"] else "raté"}, cause probable : {h["v"]}{stats}')
        if h.get('abs'):
            print('    absents apparus après le choix : ' + ', '.join(h['abs']))


def cmd_brief():
    load()
    derive()
    ha, aa = league_goals()
    print(f'Aujourd’hui {NOW:%d/%m %H:%M}. Résultats jusqu’au {D["meta"]["through"]}. '
          f'Buts par match : {fr(ha, 2)} à domicile, {fr(aa, 2)} à l’extérieur.\n')

    def line(c, side):
        t = D['clubs'][c]
        l, s = t['l10'], t[side]
        seq = ''.join('V' if g['gf'] > g['ga'] else 'N' if g['gf'] == g['ga'] else 'D' for g in D['games'][c][:6])
        sc = ', '.join(f'{n} {b}' for n, b, _ in D['scorers'].get(c, [])[:3])
        ab = ', '.join(f'{e[0]} ({e[1]}, {e[2]})' for e in D['abs'].get(c, []))
        return (f'  {c} {t["pos"]}e {t["pts"]} pts {t["g"]}-{t["n"]}-{t["p"]} {t["bp"]}:{t["bc"]} | {side} {s["g"]}-{s["n"]}-{s["p"]} {s["bp"]}:{s["bc"]} '
                f'| récents (dernier d’abord) {seq}\n    10 derniers : buts {l["gf"]}/{l["ga"]}, tirs {l["s"]}/{l["sa"]}, cadrés {l["st"]}/{l["sta"]}, '
                f'conversion {l["conv"]} %, arrêts {l["stop"]} %, corners {l["cor"]}, sans encaisser {l["cs"]}, rouges {l["r"]}\n'
                f'    buteurs : {sc or "-"}\n    absents : {ab or "-"}')

    todo = [m for m in upcoming() if not m.get('pick')]
    print(f'AFFICHES SANS ANALYSE ({len(todo)}) :')
    for m in upcoming():
        flag = 'à écrire' if not m.get('pick') else f'déjà écrit : {m["pick"]} {m["p"]} %'
        print(f'\n{m["id"]}  J{m["round"]} {m["day"]} {m["time"] or "heure à fixer"}  [{flag}]')
        print(line(m['home'], 'home'))
        print(line(m['away'], 'away'))
        r = m['raw']
        print(f'  calcul brut : {fr(r["lh"], 2)} - {fr(r["la"], 2)} buts, dom/nul/ext {r["p"]}. Fournisseur : {m["prov"]}')
    missing = [c for c in CLUBS if not D['teamText'].get(c)]
    print('\nTEXTES DE CLUB à écrire :', ' '.join(missing) or 'aucun')
    stale = stale_texts()
    print('TEXTES DE CLUB à mettre à jour (le club a joué depuis) :', ' '.join(stale) or 'aucun')
    shown = {c for m in upcoming() for c in (m['home'], m['away'])}
    for c in stale:
        if c not in shown:
            print(line(c, 'home'))
    review_brief()


def clean(s, where, low=20, high=600):
    if not isinstance(s, str) or not low <= len(s.strip()) <= high:
        die(f'{where} : texte de {low} à {high} caractères attendu.')
    if '<' in s:
        die(f'{where} : pas de balise ni de « < » dans un texte.')
    return s.strip()


def cmd_texts(path):
    load()
    derive()
    T = json.load(open(path, encoding='utf-8'))
    unknown = set(T) - {'matches', 'teams', 'reviews', 'rules'}
    if unknown:
        die('clés inconnues : ' + ', '.join(sorted(unknown)))
    by_id = {m['id']: m for m in D['matches']}
    for mid, t in T.get('matches', {}).items():
        m = by_id.get(mid)
        if not m:
            die(f'affiche inconnue : {mid}')
        if m['res'] is not None or started(m):
            print(f'IGNORÉ {mid} : le match a commencé, le pronostic est figé.')
            continue
        pick = t['pick'].upper()
        if pick not in (m['home'], m['away'], 'N'):
            die(f'{mid} : pick doit valoir {m["home"]}, {m["away"]} ou N.')
        p = t['p']
        if not isinstance(p, int) or not 34 <= p <= 90:
            die(f'{mid} : p doit être un entier de 34 à 90.')
        why = t.get('why', [])
        if not 1 <= len(why) <= 3 or set(why) - WHY:
            die(f'{mid} : 1 à 3 raisons parmi {sorted(WHY)}.')
        keys = [clean(k, f'{mid} keys', 20, 260) for k in t['keys']]
        if len(keys) != 3:
            die(f'{mid} : trois points clés attendus.')
        m.update(pick=pick, p=p, why=why, keys=keys, conf='forte' if p >= 62 else 'moyenne' if p >= 48 else 'faible',
                 title=clean(t['title'], f'{mid} title', 8, 90), lead=clean(t['lead'], f'{mid} lead', 20, 220),
                 swing=clean(t['swing'], f'{mid} swing'), opinion=clean(t['opinion'], f'{mid} opinion', 60, 700),
                 written=STAMP, basis=D['meta']['through'],
                 snap={'out': {c: [e[0] for e in D['abs'].get(c, []) if e[1] in ('out', 'susp', 'q')] for c in (m['home'], m['away'])},
                       'pos': {c: D['clubs'][c]['pos'] for c in (m['home'], m['away'])}, 'prov': m.get('prov')})
    for c, s in T.get('teams', {}).items():
        c = code(c, 'teams')
        D['teamText'][c] = clean(s, f'teams {c}', 60, 700)
        D.setdefault('teamDate', {})[c] = D['games'][c][0]['date'] if D['games'].get(c) else D['meta']['through']
    hist = {h['id']: h for h in D['history']}
    for mid, s in T.get('reviews', {}).items():
        if mid not in hist:
            die(f'reviews : match non jugé {mid}')
        hist[mid]['note'] = clean(s, f'reviews {mid}', 20, 500)
    if 'rules' in T:
        if len(T['rules']) > MAX_RULES:
            die(f'{MAX_RULES} règles au plus.')
        old = {r['text']: r for r in D['rules']}
        rules = []
        for r in T['rules']:
            text = clean(r['text'], 'règle', 20, 240)
            if text in old:
                rules.append(old[text])
                continue
            if len(D['history']) < MIN_GRADED or len(set(r['cases'])) < MIN_CASES or set(r['cases']) - set(hist):
                die(f'règle nouvelle refusée : il faut {MIN_GRADED} matchs jugés et {MIN_CASES} cas connus.')
            rules.append({'text': text, 'cases': sorted(set(r['cases'])), 'since': NOW.date().isoformat()})
        D['rules'] = rules
    save()


def cmd_check():
    load()
    derive()
    res = D['results']
    if len({(r[1], r[2]) for r in res}) != len(res):
        ERRORS.append('un même match figure deux fois dans les résultats')
    if sum(t['j'] for t in D['clubs'].values()) != 2 * len(res):
        ERRORS.append('nombre de matchs joués incohérent')
    wins = sum(r[3] != r[4] for r in res)
    pts = sum(t['pts'] - t['pen'] for t in D['clubs'].values())
    if pts != 3 * wins + 2 * (len(res) - wins):
        ERRORS.append('total des points incohérent')
    soon = upcoming()
    for m in soon:
        if not m.get('pick'):
            (ERRORS if dt.datetime.fromisoformat(m['ts']) - NOW < dt.timedelta(days=4) else WARNINGS).append(f'{m["id"]} : affiche sans analyse')
        if not m.get('prov'):
            WARNINGS.append(f'{m["id"]} : pas de probabilité du fournisseur')
    if not soon:
        WARNINGS.append('aucune affiche dans les 10 jours : ajouter le calendrier ([fixtures])')
    for c in CLUBS:
        if not D['teamText'].get(c):
            ERRORS.append(f'{c} : texte de club manquant')
        if len(D['games'][c]) < 1:
            ERRORS.append(f'{c} : aucun match joué')
    if stale_texts():
        WARNINGS.append('textes de club à mettre à jour : ' + ' '.join(stale_texts()))
    late = [m['id'] for m in D['matches'] if m['res'] is None and NOW - dt.datetime.fromisoformat(m['ts']) > dt.timedelta(days=3)]
    if late:
        WARNINGS.append('résultats en retard (ou matchs reportés) : ' + ' '.join(late))
    for w in WARNINGS:
        print('ATTENTION :', w)
    for e in ERRORS:
        print('ERREUR :', e)
    print('OK, publiable.' if not ERRORS else 'NON publiable.')
    sys.exit(1 if ERRORS else 0)


if __name__ == '__main__':
    cmds = {'sync': cmd_sync, 'facts': cmd_facts, 'brief': cmd_brief, 'texts': cmd_texts, 'check': cmd_check}
    if len(sys.argv) < 2 or sys.argv[1] not in cmds:
        print(__doc__)
        sys.exit(2)
    cmds[sys.argv[1]](*sys.argv[2:])
