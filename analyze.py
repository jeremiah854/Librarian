#!/usr/bin/env python3
from __future__ import annotations
import argparse,csv,html,json,re,unicodedata
from collections import Counter
from pathlib import Path
from typing import Any
VERSION='0.2.0'

def norm(v:Any)->str:
 s=unicodedata.normalize('NFKD',str(v or '')).encode('ascii','ignore').decode().lower().replace('&',' and ')
 s=re.sub(r'\bthe\b',' ',s); return ' '.join(re.sub(r'[^a-z0-9]+',' ',s).split())
def split(v): return [x.strip() for x in str(v or '').split('|') if x.strip()]
def si(v):
 try:return int(float(v))
 except:return 0
def sf(v):
 try:return float(v)
 except:return 0.0
def read(path):
 with path.open(encoding='utf-8-sig',newline='') as f:return list(csv.DictReader(f))
def write(path,rows,fields):
 with path.open('w',encoding='utf-8-sig',newline='') as f:
  w=csv.DictWriter(f,fieldnames=fields,extrasaction='ignore');w.writeheader();w.writerows(rows)
def counts(rows,field):
 c=Counter()
 for r in rows:c.update(split(r.get(field)))
 return c

C=[
('Miracle Mile',1988,['Drama','Science Fiction','Thriller'],['cult','1980s','apocalypse'],'A tense 1980s end-of-the-world thriller.'),
('The Hidden',1987,['Action','Crime','Horror','Science Fiction'],['cult','1980s','practical effects'],'Alien-possession action with police-thriller momentum.'),
('Streets of Fire',1984,['Action','Crime','Music','Thriller'],['cult','1980s','cars'],'Walter Hill rock-and-roll action.'),
('Runaway',1984,['Crime','Science Fiction','Thriller'],['1980s','technology','deep cut'],'Michael Crichton near-future police thriller.'),
('Cherry 2000',1987,['Action','Adventure','Science Fiction'],['cult','road movie','1980s'],'Colorful post-apocalyptic road adventure.'),
('Split Second',1992,['Action','Crime','Horror','Science Fiction'],['cult','1990s','monster'],'Rutger Hauer hunts a creature in flooded future London.'),
('No Escape',1994,['Action','Drama','Science Fiction'],['1990s','dystopia','deep cut'],'Muscular dystopian prison-island adventure.'),
('Soldier',1998,['Action','Science Fiction'],['1990s','military sci-fi','cult'],'Kurt Russell in lean military science fiction.'),
('Darkman',1990,['Action','Science Fiction','Thriller'],['1990s','cult','comic book'],'Sam Raimi original pulp superhero film.'),
('Brainstorm',1983,['Science Fiction','Thriller'],['1980s','technology','deep cut'],'Thoughtful experiential-recording technology thriller.'),
('Capricorn One',1977,['Action','Thriller'],['1970s','space','conspiracy'],'Space-program conspiracy thriller.'),
('Outland',1981,['Action','Crime','Science Fiction','Thriller'],['1980s','space','western'],'High Noon on a mining moon.'),
('Enemy Mine',1985,['Drama','Science Fiction'],['1980s','space','military sci-fi'],'Humane military-science-fiction survival story.'),
('The Last Starfighter',1984,['Action','Adventure','Family','Science Fiction'],['1980s','nostalgia','space'],'Foundational Xennial arcade-game wish fulfillment.'),
('Flight of the Navigator',1986,['Adventure','Family','Science Fiction'],['1980s','nostalgia','family'],'Warm Amblin-era childhood science fiction.'),
('Explorers',1985,['Adventure','Family','Science Fiction'],['1980s','nostalgia','space'],'Joe Dante kid-built-spaceship adventure.'),
('The Wraith',1986,['Action','Horror','Science Fiction','Thriller'],['1980s','cars','cult'],'Supernatural revenge and performance cars.'),
('The Car',1977,['Horror','Mystery','Thriller'],['1970s','cars','cult'],'Demonic-car cult thriller.'),
('Vanishing Point',1971,['Action','Crime','Drama'],['1970s','cars','road movie'],'Essential counterculture road movie.'),
('Dirty Mary Crazy Larry',1974,['Action','Crime','Thriller'],['1970s','cars','road movie'],'Hard-driving outlaw chase film.'),
('The Driver',1978,['Action','Crime','Thriller'],['1970s','cars','cult'],'Walter Hill minimalist getaway-driver classic.'),
('Duel',1971,['Action','Thriller'],['1970s','road movie','Spielberg'],'Spielberg relentless road thriller.'),
('Breakdown',1997,['Action','Mystery','Thriller'],['1990s','road movie','deep cut'],'Tightly engineered highway thriller.'),
('Black Dog',1998,['Action','Crime','Thriller'],['1990s','trucks','road movie'],'Patrick Swayze and big-rig action.'),
('Sorcerer',1977,['Adventure','Drama','Thriller'],['1970s','trucks','survival'],'Punishing transport thriller with extraordinary stunts.'),
('Southern Comfort',1981,['Action','Thriller'],['1980s','military','survival'],'National Guardsmen trapped in hostile terrain.'),
('To Live and Die in L.A.',1985,['Action','Crime','Thriller'],['1980s','cars','crime'],'Stylish crime cinema with a defining car chase.'),
('Thief',1981,['Action','Crime','Drama','Thriller'],['1980s','crime','neo-noir'],'Michael Mann professional-criminal classic.'),
('The Long Kiss Goodnight',1996,['Action','Crime','Mystery','Thriller'],['1990s','spy','cult'],'Sharp Shane Black action thriller.'),
('Ronin',1998,['Action','Crime','Thriller'],['1990s','cars','spy'],'Intelligent mercenary thriller with practical car chases.'),
('Sneakers',1992,['Comedy','Crime','Drama','Thriller'],['1990s','technology','ensemble'],'Clever technology caper with exceptional ensemble.'),
('Real Genius',1985,['Comedy','Romance','Science Fiction'],['1980s','technology','college'],'Smart campus comedy with lasers.'),
('Deep Rising',1998,['Action','Adventure','Horror','Science Fiction'],['1990s','monster','cult'],'Cruise-ship creature feature.'),
('Leviathan',1989,['Adventure','Horror','Science Fiction','Thriller'],['1980s','underwater','monster'],'Underwater creature horror adjacent to Alien and The Abyss.'),
('DeepStar Six',1989,['Action','Horror','Science Fiction','Thriller'],['1980s','underwater','monster'],'Essential 1989 underwater-horror entry.'),
('The Relic',1997,['Horror','Mystery','Science Fiction','Thriller'],['1990s','monster','museum'],'Museum-set creature feature.'),
('Mimic',1997,['Horror','Science Fiction','Thriller'],['1990s','monster','urban'],'Guillermo del Toro giant-insect thriller.'),
('The Faculty',1998,['Horror','Mystery','Science Fiction'],['1990s','nostalgia','alien'],'Late-1990s high-school alien invasion.'),
('In the Mouth of Madness',1994,['Horror','Mystery','Thriller'],['1990s','cosmic horror','cult'],'John Carpenter reality-bending horror.'),
('Prince of Darkness',1987,['Horror','Mystery','Science Fiction'],['1980s','cosmic horror','cult'],'Carpenter mixes theology and quantum physics.'),
('The Frighteners',1996,['Comedy','Horror','Mystery'],['1990s','ghosts','cult'],'Peter Jackson supernatural comedy-thriller.'),
('The Monster Squad',1987,['Action','Comedy','Fantasy','Horror'],['1980s','nostalgia','monsters'],'Universal monsters meet Goonies-era adventure.'),
('Big Trouble in Little China',1986,['Action','Adventure','Comedy','Fantasy'],['1980s','cult','fantasy'],'Foundational action-fantasy comedy.'),
('The Rocketeer',1991,['Action','Adventure','Family','Science Fiction'],['1990s','pulp','nostalgia'],'Beautiful aviation and superhero pulp adventure.'),
('The Shadow',1994,['Action','Adventure','Fantasy','Thriller'],['1990s','pulp','superhero'],'Lavish 1990s pulp-superhero cinema.'),
('The Phantom',1996,['Action','Adventure'],['1990s','pulp','superhero'],'Brightly earnest pulp adventure.'),
('Hudson Hawk',1991,['Action','Adventure','Comedy'],['1990s','cult','heist'],'Strange cartoonish Bruce Willis heist comedy.'),
('Matinee',1993,['Comedy','Drama'],['1990s','movies','nostalgia'],'Joe Dante tribute to monster movies and Cold War childhood.'),
('Frequency',2000,['Drama','Science Fiction','Thriller'],['2000s','time travel','family'],'Sincere father-son time-bending thriller.'),
('The Thirteenth Floor',1999,['Mystery','Science Fiction','Thriller'],['1990s','simulation','neo-noir'],'Simulation thriller overshadowed by The Matrix.'),
('Dark City',1998,['Mystery','Science Fiction','Thriller'],['1990s','neo-noir','cult'],'Reality-bending science-fiction noir.'),
('Strange Days',1995,['Crime','Drama','Science Fiction','Thriller'],['1990s','technology','neo-noir'],'Visceral near-future technology thriller.'),
('The 13th Warrior',1999,['Action','Adventure','History'],['1990s','historical','cult'],'Muscular historical ensemble adventure.'),
('The Ghost and the Darkness',1996,['Adventure','Drama','History','Thriller'],['1990s','survival','historical'],'Sweeping Tsavo-lions survival adventure.'),
('The Edge',1997,['Action','Adventure','Drama'],['1990s','survival','wilderness'],'Smart wilderness-survival thriller.'),
('Executive Decision',1996,['Action','Adventure','Thriller'],['1990s','aviation','ensemble'],'Methodical airborne counterterrorism thriller.'),
('Broken Arrow',1996,['Action','Adventure','Thriller'],['1990s','military','nuclear'],'John Woo and stolen nuclear weapons.'),
('Daylight',1996,['Action','Adventure','Thriller'],['1990s','disaster','survival'],'Practical-effects tunnel disaster film.'),
('Hard Rain',1998,['Action','Crime','Thriller'],['1990s','disaster','heist'],'Flooded-town armored-car heist.'),
('The Core',2003,['Action','Adventure','Science Fiction','Thriller'],['2000s','disaster','science'],'Magnificently earnest science-disaster adventure.'),
("Dante's Peak",1997,['Action','Adventure','Thriller'],['1990s','disaster','volcano'],'Defining 1990s volcano disaster film.'),
('Volcano',1997,['Action','Drama','Thriller'],['1990s','disaster','volcano'],'Urban counterpart to Dante’s Peak.'),
('The Poseidon Adventure',1972,['Action','Adventure','Drama','Thriller'],['1970s','disaster','ensemble'],'Foundational all-star disaster film.'),
('The Towering Inferno',1974,['Action','Drama','Thriller'],['1970s','disaster','ensemble'],'Apex of 1970s all-star disaster cinema.')]
F={
'Alien':[('Alien',1979),('Aliens',1986),('Alien 3',1992),('Alien Resurrection',1997),('Prometheus',2012),('Alien: Covenant',2017),('Alien: Romulus',2024)],
'Predator':[('Predator',1987),('Predator 2',1990),('Predators',2010),('The Predator',2018),('Prey',2022)],
'Indiana Jones':[('Raiders of the Lost Ark',1981),('Indiana Jones and the Temple of Doom',1984),('Indiana Jones and the Last Crusade',1989),('Indiana Jones and the Kingdom of the Crystal Skull',2008),('Indiana Jones and the Dial of Destiny',2023)],
'Jurassic':[('Jurassic Park',1993),('The Lost World: Jurassic Park',1997),('Jurassic Park III',2001),('Jurassic World',2015),('Jurassic World: Fallen Kingdom',2018),('Jurassic World Dominion',2022),('Jurassic World Rebirth',2025)],
'Back to the Future':[('Back to the Future',1985),('Back to the Future Part II',1989),('Back to the Future Part III',1990)],
'Ghostbusters':[('Ghostbusters',1984),('Ghostbusters II',1989),('Ghostbusters',2016),('Ghostbusters: Afterlife',2021),('Ghostbusters: Frozen Empire',2024)],
'Terminator':[('The Terminator',1984),('Terminator 2: Judgment Day',1991),('Terminator 3: Rise of the Machines',2003),('Terminator Salvation',2009),('Terminator Genisys',2015),('Terminator: Dark Fate',2019)],
'Rocky / Creed':[('Rocky',1976),('Rocky II',1979),('Rocky III',1982),('Rocky IV',1985),('Rocky V',1990),('Rocky Balboa',2006),('Creed',2015),('Creed II',2018),('Creed III',2023)],
'Rambo':[('First Blood',1982),('Rambo: First Blood Part II',1985),('Rambo III',1988),('Rambo',2008),('Rambo: Last Blood',2019)],
'Die Hard':[('Die Hard',1988),('Die Hard 2',1990),('Die Hard with a Vengeance',1995),('Live Free or Die Hard',2007),('A Good Day to Die Hard',2013)],
'Lethal Weapon':[('Lethal Weapon',1987),('Lethal Weapon 2',1989),('Lethal Weapon 3',1992),('Lethal Weapon 4',1998)],
'The Matrix':[('The Matrix',1999),('The Matrix Reloaded',2003),('The Matrix Revolutions',2003),('The Matrix Resurrections',2021)],
'Mad Max':[('Mad Max',1979),('Mad Max 2',1981),('Mad Max Beyond Thunderdome',1985),('Mad Max: Fury Road',2015),('Furiosa: A Mad Max Saga',2024)],
'Beverly Hills Cop':[('Beverly Hills Cop',1984),('Beverly Hills Cop II',1987),('Beverly Hills Cop III',1994),('Beverly Hills Cop: Axel F',2024)],
'The Mummy':[('The Mummy',1999),('The Mummy Returns',2001),('The Mummy: Tomb of the Dragon Emperor',2008)],
'Men in Black':[('Men in Black',1997),('Men in Black II',2002),('Men in Black 3',2012),('Men in Black: International',2019)]}
P={'Blockbuster Adventure':({'Action','Adventure'},set()),'Science-Fiction Imagination':({'Science Fiction'},set()),'Xennial Nostalgia':({'Adventure','Comedy','Family','Fantasy','Science Fiction'},{'1980s','1990s'}),'Cult and Offbeat Cinema':({'Horror','Mystery','Science Fiction'},{'1970s','1980s','1990s'}),'Disaster and Survival':({'Action','Adventure','Thriller'},set()),'Crime and Heist':({'Crime','Thriller'},set()),'Fantasy Worlds':({'Fantasy','Adventure'},set()),'Family Rewatchability':({'Family','Animation','Comedy'},{'1980s','1990s','2000s'}),'Practical-Effects Era':({'Action','Horror','Science Fiction'},{'1970s','1980s','1990s'})}

def main():
 ap=argparse.ArgumentParser();ap.add_argument('--input',default='./output');ap.add_argument('--output',default='./output');a=ap.parse_args();inp,out=Path(a.input),Path(a.output);out.mkdir(parents=True,exist_ok=True)
 if not (inp/'movies.csv').exists(): print('Missing movies.csv');return 2
 m=read(inp/'movies.csv');g,d,actors=counts(m,'genres'),counts(m,'directors'),counts(m,'actors');dec=Counter()
 for r in m:
  y=si(r.get('year'));dec[f'{y//10*10}s' if y else 'Unknown']+=1
 own={(norm(r.get('title')),si(r.get('year'))) for r in m};ownt={x for x,_ in own};mg=max(g.values(),default=1);md=max(dec.values(),default=1)
 rec=[]
 for title,year,cg,tags,why in C:
  if norm(title) in ownt or (norm(title),year) in own:continue
  ga=sum(g[x]/mg for x in cg)/len(cg);da=dec[f'{year//10*10}s']/md;sp=min(1,sum(x in {'cult','nostalgia','cars','road movie','disaster','military sci-fi','practical effects','deep cut'} for x in tags)/3);score=round(70+29*min(1,.58*ga+.25*da+.17*sp))
  rec.append({'rank':0,'score':score,'title':title,'year':year,'genres':' | '.join(cg),'tags':' | '.join(tags),'why':f"Matches strong genres: {', '.join(sorted(cg,key=lambda x:g[x],reverse=True)[:3])}. Fits the {year//10*10}s. {why}"})
 rec.sort(key=lambda x:(-x['score'],x['year'],x['title']))
 for i,r in enumerate(rec,1):r['rank']=i
 gaps=[]
 for name,items in F.items():
  have=[];miss=[]
  for t,y in items:(have if norm(t) in ownt or (norm(t),y) in own else miss).append(f'{t} ({y})')
  if have and miss:gaps.append({'franchise':name,'owned':len(have),'total':len(items),'completion_percent':round(100*len(have)/len(items)),'missing_count':len(miss),'missing_titles':' | '.join(miss),'owned_titles':' | '.join(have)})
 gaps.sort(key=lambda x:(-x['completion_percent'],x['missing_count'],x['franchise']))
 dirs=[{'rank':i,'director':n,'movie_count':c,'affinity_level':'Very High' if c>=12 else 'High' if c>=8 else 'Established'} for i,(n,c) in enumerate(d.most_common(40),1)]
 unw=[];up=[]
 for r in m:
  y=si(r.get('year'));rating=max(sf(r.get('critic_rating')),sf(r.get('audience_rating')))
  if si(r.get('view_count'))==0 and rating>=7:unw.append({'title':r.get('title'),'year':y,'critic_rating':r.get('critic_rating'),'audience_rating':r.get('audience_rating'),'genres':r.get('genres'),'added_at':r.get('added_at')})
  if '4k' not in {x.lower() for x in split(r.get('video_resolutions'))} and y and y<2010 and rating>=7:up.append({'title':r.get('title'),'year':y,'current_resolution':r.get('video_resolutions'),'best_rating':rating,'genres':r.get('genres'),'total_size_gb':r.get('total_size_gb')})
 unw.sort(key=lambda x:(-max(sf(x['critic_rating']),sf(x['audience_rating'])),x['title']));up.sort(key=lambda x:(-x['best_rating'],x['title']));unw=unw[:75];up=up[:100]
 dims=[]
 for name,(wg,wd) in P.items():
  gs=sum(g[x]/mg for x in wg)/len(wg);ds=sum(dec[x]/md for x in wd)/len(wd) if wd else .55;dims.append({'dimension':name,'score':round(100*(.72*gs+.28*ds))})
 dims.sort(key=lambda x:x['score'],reverse=True)
 profile={'generated_by':f'Librarian {VERSION}','movie_count':len(m),'dimensions':dims,'top_genres':g.most_common(25),'top_decades':dec.most_common(),'top_directors':d.most_common(40),'top_actors':actors.most_common(40),'methodology':{'recommendations':'Bundled seed catalog scored by genre, decade, and special-interest affinity; owned titles removed.','franchises':'Curated franchise definitions matched by normalized title and year.','limitations':'No external metadata is used. Plex watch history may be incomplete after migration.'}}
 write(out/'recommendations.csv',rec,['rank','score','title','year','genres','tags','why']);write(out/'franchise_gaps.csv',gaps,['franchise','owned','total','completion_percent','missing_count','missing_titles','owned_titles']);write(out/'director_affinity.csv',dirs,['rank','director','movie_count','affinity_level']);write(out/'unwatched_gems.csv',unw,['title','year','critic_rating','audience_rating','genres','added_at']);write(out/'upgrade_candidates.csv',up,['title','year','current_resolution','best_rating','genres','total_size_gb']);(out/'collection_profile.json').write_text(json.dumps(profile,indent=2),encoding='utf-8')
 esc=lambda x:html.escape(str(x if x is not None else ''))
 def table(title,rows,fields,limit=None):
  rows=rows[:limit] if limit else rows;head=''.join(f'<th>{esc(l)}</th>' for _,l in fields);body=''.join('<tr>'+''.join(f'<td>{esc(r.get(k,""))}</td>' for k,_ in fields)+'</tr>' for r in rows);return f'<section><h2>{esc(title)}</h2><table><thead><tr>{head}</tr></thead><tbody>{body}</tbody></table></section>'
 bars=''.join(f'<div class="bar"><span>{esc(x["dimension"])}</span><i><b style="width:{x["score"]}%"></b></i><strong>{x["score"]}</strong></div>' for x in dims)
 css='body{font-family:system-ui,sans-serif;max-width:1500px;margin:auto;padding:2rem;background:#111;color:#eee}.muted{color:#aaa}.cards{display:grid;grid-template-columns:repeat(auto-fit,minmax(160px,1fr));gap:1rem;margin:2rem 0}.card,.profile{border:1px solid #444;border-radius:12px;padding:1rem;background:#191919}.card strong{display:block;font-size:1.8rem}.bar{display:grid;grid-template-columns:minmax(180px,280px) 1fr 40px;gap:.8rem;align-items:center;margin:.7rem 0}.bar i{height:14px;background:#333;border-radius:10px;overflow:hidden}.bar b{display:block;height:100%;background:linear-gradient(90deg,#c6932f,#f0c45d)}section{margin:3rem 0;overflow:auto}table{width:100%;border-collapse:collapse;font-size:.92rem}th,td{padding:.65rem;border-bottom:1px solid #333;text-align:left;vertical-align:top}th{background:#191919;position:sticky;top:0}'
 report='<!doctype html><html><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>Librarian Phase 2</title><style>'+css+'</style></head><body><h1>Librarian Phase 2</h1><p class="muted">Local collection intelligence · version '+VERSION+'</p><div class="cards">'+''.join(f'<div class="card"><strong>{v}</strong>{k}</div>' for k,v in [('Movies analyzed',len(m)),('Recommendations',len(rec)),('Franchise gaps',len(gaps)),('Unwatched gems',len(unw)),('Upgrade candidates',len(up))])+'</div><div class="profile"><h2>Collection personality</h2>'+bars+'</div>'+table('Highest-probability missing films',rec,[('rank','#'),('score','Score'),('title','Title'),('year','Year'),('tags','Signals'),('why','Why it fits')],40)+table('Incomplete franchises',gaps,[('franchise','Franchise'),('completion_percent','Complete %'),('owned','Owned'),('total','Total'),('missing_titles','Missing')])+table('Director affinity',dirs,[('rank','#'),('director','Director'),('movie_count','Movies'),('affinity_level','Affinity')],30)+table('Highly rated films already owned but unwatched',unw,[('title','Title'),('year','Year'),('critic_rating','Critic'),('audience_rating','Audience'),('genres','Genres')],40)+table('Potential 4K upgrade candidates',up,[('title','Title'),('year','Year'),('current_resolution','Current'),('best_rating','Rating'),('genres','Genres')],40)+'</body></html>'
 (out/'phase2_report.html').write_text(report,encoding='utf-8');print(f'Analyzed {len(m)} movies.');print(f'Wrote {len(rec)} recommendations and {len(gaps)} franchise gaps.');print(out/'phase2_report.html');return 0
if __name__=='__main__':raise SystemExit(main())
