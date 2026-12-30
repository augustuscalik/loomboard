# Loomboard

**Un tableau de projet auto-hébergé pour les petites équipes matérielles : discussion, tâches, pièces, décisions et un éditeur partagé de schémas de câblage au même endroit, avec Claude à l'intérieur.**

[English](../README.md) · [Türkçe](README.tr.md) · [Deutsch](README.de.md) · [Español](README.es.md) · Français

![Discussion, Claude et le schéma partagé](images/hero.png)

Conçu pour les projets où chaque conversation devient une pièce à acheter, une tâche à faire ou un fil à tirer : électronique automobile, swaps moteur, machines faites maison, petites équipes produit. Deux personnes peuvent dessiner le même schéma en même temps, un message devient une décision ou une tâche en un clic, et Claude répond quand on le lui demande, range les choses dans le tableau et dessine des schémas.

> **Une clé API Claude est obligatoire.** Loomboard repose sur l'API Claude d'Anthropic et ne parle à aucun autre service. Sans clé valide, l'application affiche un écran de verrouillage.

## Fonctionnalités

| | |
|---|---|
| **Discussion** | Messagerie en direct, photos, réponses, réactions, messages épinglés, liens cliquables, transformer un message en décision, tâche ou note |
| **Claude** | « Laisser Claude répondre » ou `@claude` : réponses en streaming, enregistrements dans le tableau, dessin de schémas, lecture de photos, recherche web facultative, plafonds de dépense mensuels par personne et au total |
| **Tâches** | Tableau à quatre colonnes, glisser-déposer, priorité, échéance, listes de contrôle, responsable, notifications à l'attribution et le jour de l'échéance |
| **Pièces** | Statut (à acheter, commandée, en stock, montée), fournisseur, référence, prix unitaire, coût total, lien vers la fiche technique, import Excel / CSV / BOM KiCad, export CSV |
| **Décisions et notes** | Décisions avec leurs raisons, liens entre enregistrements, notes sur chaque enregistrement |
| **Schémas** | Schémas de câblage partagés : plus de 40 symboles, boîtiers et connecteurs avec broches, fils colorés routés automatiquement, section et longueur, versions, bibliothèque de symboles partagée, PNG / SVG / PDF |
| **Sorties faisceau** | Liste des fils (de/vers), liste de coupe, brochage des connecteurs, contrôle des broches libres, liste de pièces tirée du schéma |
| **Et aussi** | Recherche dans tous les projets (Ctrl+K), sous-projets, historique de qui a fait quoi, installable sur téléphone (PWA), notifications push, thème clair et sombre |
| **Langues** | English, Türkçe, Deutsch, Español, Français : chacun choisit la sienne ; Claude répond dans cette langue |

<table>
<tr>
<td width="50%"><img src="images/wire-list.png" alt=""><br><sub>Liste des fils, liste de coupe et contrôles tirés du schéma</sub></td>
<td width="50%"><img src="images/tasks.png" alt=""><br><sub>Tâches : priorité, listes de contrôle, glisser-déposer</sub></td>
</tr>
<tr>
<td><img src="images/parts.png" alt=""><br><sub>Pièces : statut, prix, total</sub></td>
<td><img src="images/search.png" alt=""><br><sub>Ctrl+K : messages, tâches, pièces, schémas</sub></td>
</tr>
</table>

## Démarrage rapide

Il faut Docker avec Compose, un nom de domaine, un client OAuth Google et une [clé API Claude](https://console.anthropic.com).

```sh
cp .env.example .env && chmod 600 .env     # à remplir : domaine, mot de passe de la base, Google, Claude
docker compose up -d --build
docker compose exec app python -m app.admin add-user YOU@EXAMPLE.COM "Your Name" --admin
```

Facultatif : charger le projet d'exemple (électronique de carrosserie d'une Mercedes W124 de 1986) pour découvrir l'outil :

```sh
docker compose exec -T app python -m app.admin import - --owner YOU@EXAMPLE.COM < examples/w124.json
```

- **La connexion** se fait uniquement avec Google (OpenID Connect) et seulement pour les adresses de la liste d'autorisation, gérée par l'administrateur dans l'application. Dans Google Cloud > APIs & Services > Credentials, créez un client OAuth (Web application) avec l'URI de redirection `https://VOTRE_DOMAINE/auth/google/callback`.
- **Certificat :** `TLS_MODE=local` produit un certificat auto-signé (avertissement du navigateur). Pour un vrai certificat, mettez `TLS_MODE=cloudflare` et un `CLOUDFLARE_API_TOKEN` limité à la modification DNS de votre zone (Let's Encrypt en DNS-01, aucun port à ouvrir).
- **Claude :** `ANTHROPIC_API_KEY` est obligatoire. `CLAUDE_MODEL` choisit le modèle ; `CLAUDE_USER_USD` et `CLAUDE_TOTAL_USD` sont les plafonds mensuels en USD par personne et au total.
- Après une modification de `.env`, lancez `docker compose up -d` (`restart` ne le relit pas).

### Mise en ligne

La méthode recommandée est un Cloudflare Tunnel : aucun port n'est ouvert sur la box ou le pare-feu.

1. Cloudflare Zero Trust > Networks > Tunnels : créez un tunnel et ajoutez un public hostname avec le service `http://app:8000`.
2. Ajoutez `TUNNEL_TOKEN=...` et `COMPOSE_PROFILES=tunnel` dans `.env`, puis `docker compose up -d`.

### Téléphones et notifications

Android / Chrome : menu > « Ajouter à l'écran d'accueil ». iPhone / iPad : Safari > Partager > « Sur l'écran d'accueil ». Les notifications s'activent par appareil avec le bouton cloche en bas à gauche.

## Sauvegardes

Le service `backup` exporte la base dans `BACKUP_DIR` chaque nuit à 03:00, restaure l'export dans une base temporaire et compare le nombre de lignes ; les photos sont archivées à côté. Les sauvegardes de plus de `BACKUP_DAYS` jours sont supprimées. Elles se trouvent sur le même disque que le serveur ; copiez régulièrement le dossier ailleurs. Les commandes de restauration sont dans le [README anglais](../README.md#backups).

## Sécurité

- Pas de mots de passe : connexion uniquement avec Google (OpenID Connect avec `state`, `nonce`, PKCE, `email_verified`) et une liste d'autorisation.
- Le cookie de session est `__Host-`, HttpOnly, Secure, SameSite=Lax ; le serveur n'en conserve que l'empreinte.
- Chaque point d'accès de projet vérifie l'appartenance ; un non-membre ne peut même pas savoir qu'un projet existe.
- CSP stricte ; le texte des utilisateurs ou du modèle n'est jamais rendu en HTML ; contrôle de l'Origin à chaque écriture et sur le WebSocket.
- Limitation du nombre de requêtes par adresse, limite de taille des requêtes, HSTS.
- Claude n'est appelé que depuis le serveur avec la clé du serveur ; la clé n'atteint jamais le navigateur.

Vous avez trouvé une faille ? Merci de contacter le propriétaire du dépôt en privé avant d'ouvrir un ticket public.

## Développement

```sh
./test.sh              # tests unitaires et un test navigateur à deux utilisateurs ; ne touche jamais aux données réelles
OUT=dir ./test.sh      # écrit aussi des captures d'écran dans le dossier
```

Les tests n'appellent jamais la vraie API Claude. La structure du code est décrite dans le [README anglais](../README.md#development). Le projet a commencé en turc : les routes d'URL, les identifiants d'éléments et quelques codes enregistrés sont encore en turc ; tout le reste est en anglais.

### Ajouter une langue

Copiez `web/locales/tr.json` et `server/app/locales/tr.json` avec le code de votre langue, traduisez les valeurs et ajoutez le code à `LANGS` dans `web/js/i18n.js` et `server/app/i18n.py`.

Les traductions autres que l'anglais et le turc n'ont pas été écrites par des locuteurs natifs. Si quelque chose sonne faux dans votre langue, une correction du fichier de dictionnaire est la bienvenue.

## Licence

[GNU Affero General Public License v3.0](../LICENSE). Si vous exploitez une version modifiée pour d'autres personnes, vous devez leur en proposer le code source.

Copyright © 2026 Serhat Tunga Çalık
