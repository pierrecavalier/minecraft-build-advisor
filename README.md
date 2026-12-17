# Build Advisor

Un site qui, à partir d'une **seed Minecraft** et de **coordonnées X/Z**, lit le terrain
(biome, altitude, relief, eau, structures proches) et **propose un build adapté** :
emplacement précis, palette de blocs dans le style du biome, **liste des blocs à rassembler**
avec les quantités, étapes et conseils. On peut aussi **demander une idée** en quelques mots
(« une tour de mage au bord de l'eau, style gothique ») ou cliquer sur **Surprends-moi**.

## Lancer

```bash
./native/build.sh          # une fois : télécharge cubiomes et compile native/libadvisor.so
python3 -m app.server      # puis ouvrir http://127.0.0.1:8000
```

Prérequis : `gcc`, `git`, Python 3.10 ou plus. Aucune dépendance Python externe
(sauf le SDK `anthropic`, facultatif, pour les idées par Claude : voir plus bas).
`HOST` et `PORT` changent l'adresse d'écoute (`HOST=0.0.0.0 PORT=9000 python3 -m app.server`).

## Demander une idée : Claude (facultatif)

Sans rien installer, la demande est comprise par **mots-clés** (château, phare, pirate,
japonais, glace…) et l'idée vient du catalogue, avec le style demandé si vous en citez un.

Pour des idées vraiment sur mesure, le serveur peut confier la demande à **Claude**
(`claude-opus-5-5`), qui reçoit le terrain calculé (biome, relief, eau, structures, emplacements
possibles) et répond avec un build complet : palette, étapes, conseils et liste de blocs.

```bash
python3 -m venv .venv && .venv/bin/pip install anthropic
ant auth login   # ou définir ANTHROPIC_API_KEY
.venv/bin/python -m app.server
```

`ant` est ici la CLI d'Anthropic (connexion par le navigateur à un compte Claude Console),
pas Apache Ant. Si `ant` répond « Buildfile: build.xml does not exist! », c'est Apache Ant :
installez la CLI d'Anthropic ([guide](https://platform.claude.com/docs/en/cli-sdks-libraries/cli/quickstart))
et appelez-la par son chemin complet, ou utilisez simplement une clé d'API (`ANTHROPIC_API_KEY`). Chaque demande est facturée
sur ce compte ; les réponses identiques sont mises en cache tant que le serveur tourne.
Les requêtes activent le repli côté serveur d'Anthropic (`fallbacks="default"`) : si Claude
décline une demande, elle est rejouée sur le modèle de repli recommandé. Si Claude ne répond
pas du tout (pas de connexion, quota, refus), le site revient aux mots-clés et le dit.

## Vue 3D

Cliquez dans la vue pour lui donner le clavier, puis :
`Z Q S D` (ou `W A S D` en QWERTY, ce sont les mêmes touches physiques) ou les flèches pour se
déplacer, `Espace` pour monter, `Ctrl` (ou `Maj`) pour descendre, **clic droit + glisser** pour
tourner, molette pour la vitesse. Le bouton « Recentrer la caméra » revient au point de départ.
Les raccourcis que le navigateur se réserve (`Ctrl+W` ferme l'onglet en QWERTY) ne peuvent être
bloqués qu'en **plein écran** (bouton ⛶, Chrome/Edge) ; sinon, `Maj` descend aussi.

Le monde de la vue 3D pousse comme dans le jeu, à peu près : arbres selon le biome (chênes, bouleaux,
épicéas, acajous, acacias, chênes noirs, cerisiers, palétuviers, cactus) et herbes et fleurs autour du
point. Rien de tout ça n'est compté dans la liste des blocs, et la végétation s'écarte de la construction.

Les pièces fermées sont meublées toutes seules : échelle entre les étages, lits, établi, fourneau,
tonneaux, bibliothèques, table et chaises, tapis et lanternes ; bancs tournés vers l'autel dans les
églises et chapelles, tables de banquet dans les grandes salles (style `empty` pour une pièce vide).
Ces meubles sont comptés dans la liste. Le bouton **Voir l'intérieur** coupe la construction étage
par étage pour regarder dedans. Près du point, le sol est dessiné bloc par bloc (relief en escalier,
plaques de podzol, de gravier…, ombre dans les angles).

### Textures de Minecraft

La vue 3D utilise les **vraies textures du jeu** si le serveur trouve une copie de Minecraft
(Java) ; sinon elle dessine des textures simplifiées de la couleur de chaque bloc. Le titre de la
vue indique lesquelles sont utilisées. Le serveur cherche, dans l'ordre :

1. la variable d'environnement `MC_TEXTURES` (un `.jar`, un `.zip` ou un dossier contenant `assets/`) ;
2. le dossier `textures/` du projet : packs de ressources (`.zip` ou dossiers) par-dessus un client `.jar` ;
3. `.cache/`, où cette commande télécharge le client officiel depuis les serveurs de Mojang :

   ```bash
   .venv/bin/python -m app.textures --download
   ```

4. les dossiers des lanceurs : `~/.minecraft`, Prism Launcher, MultiMC, Flatpak…

`python -m app.textures` affiche la source trouvée. Relancez le serveur après en avoir ajouté une.
Les textures appartiennent à Mojang : elles sont lues sur votre machine et ne font pas partie du
projet (`.cache/` et `textures/` sont ignorés par git). Il faut un navigateur avec WebGL2 ; sans
lui, la vue reste en couleurs simples.

## Taille des builds

Le sélecteur **Taille** du formulaire limite les propositions (et « Surprends-moi ») aux petits builds
(une cabane, une chapelle, une forge… en une ou deux heures), aux moyens, ou aux grands (châteaux,
bourg fortifié, palais, cathédrale, ville portuaire…). Il est gardé dans le lien partagé (`t=`).

Le **pont** cherche le passage le plus étroit au-dessus de l'eau ou d'un ravin, d'une rive à l'autre,
et se met en travers : sa longueur suit la largeur trouvée, ses piles descendent jusqu'au fond.

## Aperçu 3D et commentaires

Chaque idée a son **modèle 3D**, posé sur le terrain à l'emplacement conseillé : façade tournée
vers l'eau (port, phare…), vers la pente (mine, troglodytes) ou vers votre point, sol aplani sous
l'emprise, fondations sur la terre ferme et pilotis dans l'eau. Les modèles utilisent des
**escaliers et des dalles** comme on le ferait en jeu : pentes des toits et des cônes, faîtages,
coins de toit, corbeaux sous les avant-toits et sous les chemins de ronde, appuis de fenêtre, marches
devant les portes, auvents, faces lisses des pyramides, pontons et terrasses en dalles. Quand le bloc
d'un style n'existe pas en escalier (terre cuite, béton, bûches…), le modèle garde des blocs pleins
et les petits détails disparaissent. La **liste des blocs** est comptée sur ce modèle (fondations
comprises), escaliers et dalles à part avec leur recette, plus les objets utiles (lits, coffres…).

Sous la vue 3D, écrivez ce que vous voulez changer : « ajoute une tour à gauche et un jardin
derrière », « un étage de plus », « enlève la cheminée », « un toit plat », « une grange au nord »…
L'aperçu et la liste se mettent à jour ; « Annuler » et « Revenir à l'original » défont les
changements. Sans Claude, le commentaire est lu par mots-clés (tour, étage, cheminée, jardin,
bassin, puits, balcon, clôture, muraille, lanternes, arbres, chemin, ponton, grange, serre,
drapeau, toit plat / pointu / dôme, fenêtres, plus grand…, avec à gauche / à droite / devant /
derrière / au nord…, et « enlève » pour retirer). Avec Claude, il réécrit le modèle librement.

## Comment ça marche

```
web/            page unique (HTML/CSS/JS sans framework) : formulaire, carte cliquable, fiche du build
web/view3d.js   vue 3D en WebGL2 pur : terrain (colonnes de 4×4 blocs), eau, balises, construction
                (blocs pleins, dalles, escaliers, vitres, portes, plantes, lanternes)
web/blocktex.js textures des blocs : celles du jeu (/tex/<nom>.png) ou générées en attendant
app/server.py   serveur HTTP (bibliothèque standard) : /api/meta, /api/suggest?seed=&x=&z=&version=,
                /api/surprise (même paramètres + exclude=ids), POST /api/idea {seed, x, z, version, prompt},
                POST /api/build {seed, x, z, version, model, palette, materials, comment?} → voxels + liste
app/world.py    accès à cubiomes via ctypes : biomes, altitude, structures, spawn, seed texte → nombre
app/analysis.py lecture du terrain sur 388 × 388 blocs autour du point → « tags » (flat, hilltop,
                coast, riverside, near_village…) + emplacements candidats (zone plate, sommet, rivage…)
app/builds.py   catalogue de 52 builds, des maisons aux ensembles (bourg, palais, port…) : conditions, préférences pondérées, emplacement, étapes
app/palettes.py styles (médiéval, nordique, japonais, désertique…) et leurs blocs
app/suggest.py  score de chaque build selon les tags, choix de l'emplacement et du style
app/models.py   modèles 3D : parties simples (pièce, toit, tour, pyramide, clôture, arbre…) → blocs,
                pose sur le terrain (rotation, fondations, pilotis, sol aplani), comptage des blocs
app/edits.py    commentaires sur la construction : Claude si configuré, sinon mots-clés
app/materials.py objets à apporter par build (lits, coffres, bateaux…)
app/ideas.py    « Surprends-moi », demande libre : Claude si configuré, sinon mots-clés
app/claude.py   appel facultatif à Claude (SDK anthropic, sortie JSON structurée, repli serveur)
app/textures.py faces et textures de chaque bloc, variantes escalier / dalle, lecture des textures
                dans votre copie du jeu (GET /api/textures, GET /tex/<nom>.png), --download
native/         petite couche C au-dessus de cubiomes (advisor.c) + script de compilation
```

**Ajouter un build** : une entrée `Build(...)` dans `app/builds.py`. `requires` liste des
groupes de tags (au moins un tag de chaque groupe doit être présent), `likes` donne des points
par tag, `sites` dit où le placer (`flat`, `peak`, `cliff`, `shore`, `riverbank`, `seabed`,
`woods`, `crossing` (pour un pont), `here`, ou `struct:village`). Les étapes peuvent utiliser `{walls}`, `{roof}`,
`{base}`, `{frame}`, `{accent}`, `{light}`, `{deco}`, remplacés par les blocs du style choisi.
Décrivez son modèle 3D dans une fonction `g_<id>()` de `app/models.py` (liste de `P("room", …)`,
`P("roof", …)`, `P("tower", …)`… ; voir `KINDS`), ses objets dans `EXTRAS` (`app/materials.py`) et
quelques mots-clés dans `KEYWORDS` (`app/ideas.py`) pour qu'on puisse le demander.

## Limites connues

- Biomes et structures : Java 1.18 à 1.21.4+, calculés par
  [cubiomes](https://github.com/Cubitect/cubiomes) (licence MIT). Depuis la 1.18, les biomes sont
  les mêmes en Bedrock pour une même seed, mais pas les structures.
- L'altitude est une **estimation** (quelques blocs d'écart, pas de grottes ni de surplombs).
- Les modèles 3D restent des **esquisses** (pas de décoration intérieure, ni trappes, murets ou
  boutons) : la liste des blocs compte ce que montre l'aperçu, prévoyez de la marge.
- La vue 3D ne reproduit pas l'éclairage du jeu (ombres, lumière des lanternes) et colore l'herbe
  d'une seule teinte par biome.
- Les structures sont des positions de génération qui passent les tests de biome : il peut rester
  de rares faux positifs (temples du désert et de la jungle, manoirs).
