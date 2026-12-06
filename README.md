# Intégration Home Assistant — D-Link DSP-W118

[![HACS Validation](https://github.com/l-dearaujo/MyDlink-Integration/actions/workflows/validate.yml/badge.svg)](https://github.com/l-dearaujo/MyDlink-Integration/actions/workflows/validate.yml)

Composant personnalisé Home Assistant pour contrôler les prises D-Link de la gamme DSP via le compte cloud mydlink. L’ajout se fait dans l’interface Home Assistant; aucun YAML n’est nécessaire.

> **Important :** cette intégration utilise une API mydlink non officielle et le cloud D-Link. Elle peut cesser de fonctionner si D-Link modifie son service ou son protocole. Les identifiants mydlink sont enregistrés dans l’entrée de configuration Home Assistant. Ce n’est pas une intégration locale.

## Installation via HACS

[![Open your Home Assistant instance and open a repository inside the Home Assistant Community Store.](https://my.home-assistant.io/badges/hacs_repository.svg)](https://my.home-assistant.io/redirect/hacs_repository/?owner=l-dearaujo&repository=MyDlink-Integration&category=integration)

1. Dans Home Assistant, ouvrez **HACS → Intégrations**.
2. Ouvre le menu **⋮ → Dépôts personnalisés**.
3. Ajoute `https://github.com/l-dearaujo/MyDlink-Integration` avec la catégorie **Intégration**.
4. Recherche **mydlink Smart Plug**, installe-le puis redémarre Home Assistant.
5. Ouvre **Paramètres → Appareils et services → Ajouter une intégration**.
6. Recherche **mydlink Smart Plug (cloud)**, puis saisis l’adresse e-mail/identifiant et le mot de passe mydlink.

HACS installe automatiquement le dossier `custom_components/mydlink` à partir de ce dépôt.

## Installation manuelle

1. Copiez le dossier `custom_components/mydlink` dans le dossier `custom_components` de Home Assistant (il doit donc y avoir `config/custom_components/mydlink/manifest.json`).
2. Redémarrez Home Assistant.
3. Ouvrez **Paramètres → Appareils et services → Ajouter une intégration**.
4. Recherchez **mydlink Smart Plug (cloud)** et saisissez l’adresse e-mail/identifiant et le mot de passe mydlink.
5. L’intégration recherche les appareils DSP de ce compte et crée une entité `switch` pour chaque prise détectée.

L’implémentation actuelle utilise les points de terminaison européens mydlink. Elle est destinée aux comptes de cette région.

## Logo

Les visuels de marque sont dans `custom_components/mydlink/brand/` :

- `icon.png` : icône carrée de l’application mydlink, affichée dans la liste des intégrations.
- `logo.png` : logo mydlink sur fond clair.
- `dark_logo.png` : variante pour les thèmes sombres.

Home Assistant charge automatiquement ces fichiers pour personnaliser l’intégration dans l’interface.

## Publication GitHub et mises à jour HACS

Le fichier `hacs.json` déclare l’intégration et sa version minimale de Home Assistant. Le workflow `.github/workflows/validate.yml` exécute la validation HACS et `hassfest` à chaque push et une fois par jour.

Pour que HACS affiche correctement le dépôt :

- la description GitHub doit mentionner l’intégration Home Assistant mydlink;
- les topics recommandés sont `home-assistant`, `hacs`, `integration` et `dlink`;
- publie une release dont le tag correspond à la version de `custom_components/mydlink/manifest.json` (actuellement `0.2.0`, par exemple avec le tag `v0.2.0`).

Sans release, HACS utilise le dernier commit de la branche par défaut, mais la version affichée sera moins lisible.

## Sécurité et limites

- N’envoyez jamais vos identifiants dans un rapport de bug ou un journal.
- Les identifiants sont fournis à Home Assistant et conservés dans les données de l’entrée de configuration.
- L’API employée n’est pas documentée ni prise en charge par D-Link.
- Le contrôle dépend d’une connexion Internet et du service mydlink.
- Le firmware DSP-W118 `1.05.01(3.5.6-b02)` n’a pas pu être testé ici avec un appareil réel; le premier ajout devra confirmer l’authentification et le contrôle.
- Le protocole cloud s’appuie notamment sur les travaux de [JTechCzech/mydlink-HA-integration](https://github.com/JTechCzech/mydlink-HA-integration).

## Licence

Ce projet est distribué sous licence [MIT](LICENSE).
