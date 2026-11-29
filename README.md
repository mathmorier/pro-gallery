# 📸 Pro Gallery — Galerie Photo & Vidéo Minimaliste par Projet

**Pro Gallery** est une application web auto-hébergeable (PWA) ultra-rapide et minimaliste conçue pour **capturer, classer et retrouver instantanément des photos et vidéos par projet** depuis un smartphone ou un ordinateur (chantiers, suivi technique, atelier DIY, impression 3D, etc.).

---

## ✨ Fonctionnalités Principales

### 📱 1. Mode « Appareil Photo » Mobile (Ouverture Directe)
Lorsque vous ouvrez l'application sur smartphone, elle démarre directement sur une **interface caméra plein écran** pensée pour l'efficacité sur le terrain :
- **Slider horizontal des projets** : faites glisser votre doigt à gauche ou à droite au-dessus du déclencheur pour sélectionner le projet cible. La photo ou la vidéo est immédiatement envoyée en arrière-plan dans ce projet, sans fenêtre de confirmation bloquante.
- **Modes `PHOTO` & `VIDÉO`** :
  - **Photo** : capture haute définition avec redressement automatique de l'orientation EXIF et conservation de la date réelle de prise de vue.
  - **Vidéo** : enregistrement vidéo + audio avec chronomètre en direct (`🔴 00:00`) et génération automatique de miniature.
- **Contrôles intégrés** : Zoom (`1x`, `2x`, `3x`), Flash / Torche (`⚡`), inversion caméra avant/arrière (`🔄`), ajout d'une **Note rapide (`✏️`)** avant la prise et bouton **`+ Projet`** pour créer un projet à la volée.
- **Support Portrait & Paysage** : l'interface bascule automatiquement les contrôles sur le côté droit lorsque vous tournez le téléphone à l'horizontale.

### 🗂️ 2. Gestion de Projets & Galerie Intelligente
- **Projets sur-mesure** : création et édition à tout moment du **Code** (ex. `PROJ-01`, `DIY`, `3D`), du **Nom** et de la **Description** de chaque projet.
- **Tri anti-alphabétique automatique (`DESC`)** : les codes projets incrémentaux les plus récents s'affichent automatiquement en tête de liste.
- **Navigation tactile par Swipe (`👆`)** :
  - **Dans la galerie** : glissez à gauche ou à droite pour passer au projet suivant ou précédent.
  - **Dans la visionneuse plein écran** : glissez à gauche ou à droite pour faire défiler les photos et vidéos.
- **Import multiple & Drag-and-Drop (PC / Mac / Mobile)** : glissez-déposez des dizaines de photos ou vidéos d'un coup depuis votre ordinateur avec barre de progression.
- **Recherche instantanée** : filtrez en temps réel par code projet, nom de projet, note/commentaire, nom de fichier ou date.
- **Archivage en 1 clic (`📦`)** : séparez vos projets **⚡ En cours** de vos projets **📦 Archivés** pour garder une liste de travail propre tout en conservant l'accès aux anciens dossiers.
- **Corbeille 30 jours (`🗑️`)** : toute photo ou vidéo supprimée est placée dans une corbeille pendant **30 jours** (avec restauration en 1 clic) avant purge automatique.
- **Téléchargement original préfixé** : lors du téléchargement d'un fichier, son nom est automatiquement préfixé par le code du projet (ex. `PROJ-01_IMG_4021.jpg`).
- **Application installable (PWA)** : peut être ajoutée sur l'écran d'accueil iOS / Android comme une application native.

---

## 🚀 Installation Rapide (Docker Compose)

### Prérequis
- [Docker](https://docs.docker.com/get-docker/) et Docker Compose installés (Linux, Windows, macOS, TrueNAS, Synology, QNAP, Proxmox LXC, Raspberry Pi...).

### 1. Cloner le dépôt
```bash
git clone https://github.com/mathmorier/pro-gallery.git
cd pro-gallery
```

### 2. Lancer l'application
```bash
docker compose up -d --build
```

L'application est immédiatement accessible sur :
👉 **`http://localhost:8102`** *(ou `http://IP_DE_VOTRE_SERVEUR:8102`)*

> 💡 **Note importante pour la caméra sur smartphone :** Les navigateurs mobiles (Safari iOS / Chrome Android) exigent une connexion sécurisée **HTTPS** (ou `localhost`) pour autoriser le flux vidéo en direct de la caméra (`getUserMedia`). Si vous accédez à l'application en HTTP simple sur votre réseau local, le bouton basculera automatiquement sur l'appareil photo système natif du téléphone. Pour profiter du viseur caméra intégré en direct, exposez l'application derrière un reverse-proxy HTTPS (Cloudflare Tunnel, Nginx Proxy Manager, Traefik, Caddy ou Tailscale).

---

## ⚙️ Configuration & Stockage

Toutes les données sont stockées localement dans le dossier `./data` monté dans le conteneur :
```text
data/
├── gallery.db            # Base de données SQLite (projets, notes, dates, corbeille)
└── photos/
    ├── originals/        # Photos et vidéos originales en pleine résolution
    └── thumbs/           # Miniatures WebP (480px) générées automatiquement
```

Vous pouvez personnaliser le port ou les projets par défaut via un fichier `.env` (voir [`.env.example`](.env.example)) :
```env
PORT=8102
DEFAULT_PROJECTS="PROJ-01:Projet Principal,DIY:Bricolage & DIY"
```

---

## 🎨 Personnalisation du Thème (Ex: Bleu Pro vs Orange DIY)

Si vous déployez plusieurs instances (par exemple une pour le travail et une pour vos projets personnels/DIY), vous pouvez changer la couleur principale en remplaçant les classes Tailwind `sky-` par `orange-`, `emerald-` ou `violet-` dans `frontend/index.html`.

---

## 🛠️ Stack Technique

- **Backend** : Python 3.11, [FastAPI](https://fastapi.tiangolo.com/), SQLite3, [Pillow (PIL)](https://python-pillow.org/) (traitement EXIF & génération de miniatures WebP).
- **Frontend** : HTML5 / JavaScript Vanilla (aucune étape de build requise), [Tailwind CSS](https://tailwindcss.com/), WebRTC (`MediaStream` / `ImageCapture` / `MediaRecorder`), Service Worker PWA.

---

## 📄 Licence

Distribué sous licence **MIT**. Libre d'utilisation, de modification et de partage !
