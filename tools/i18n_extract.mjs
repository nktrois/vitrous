// List the French strings shown to users, as keys for app/static/i18n-en.mjs.
//
//   npm install --no-save acorn@8 acorn-walk@8   (development only)
//   node tools/i18n_extract.mjs > tools/i18n-keys.json
//
// A key is what one DOM text node, one attribute or one server message holds.
// Template expressions become {0}, {1}…; the runtime treats them as wildcards.
import {readFileSync, readdirSync} from 'node:fs';
import {join, dirname} from 'node:path';
import {fileURLToPath} from 'node:url';
import {createRequire} from 'node:module';

const require = createRequire(process.cwd() + '/');
const acorn = require('acorn');
const walk = require('acorn-walk');
const ROOT = join(dirname(fileURLToPath(import.meta.url)), '..');
const STATIC = join(ROOT, 'app', 'static');
const HOLE = '\u0000';

const ACCENT = /[À-ÿ’]/;
const FRENCH = /\b(le|la|les|des|du|un|une|et|ou|pour|sur|dans|avec|sans|est|sont|pas|aucun|aucune|ton|ta|tes|ce|cette|ces|au|aux|à|de|en|par|plus|moins|seule?s?|toutes?|tous|mes|mon|ma|depuis|inconnue?|incorrecte?|indisponibles?|disponibles?|bobines?|surveillance|visuelle|locale?|locaux|imprimante|limite|atteinte|totale|initiale|maximal|transfert|interrompu|incomplet|ligne|erreur|outils|navigation|principale|plusieurs|plaques|connexion|reconnexion|automatique|observation|incertaine|estimation|suspendue|trop|volumineux|anormale|attendu|contenu|champ|couleur|emplacement|calibration|commande|modification|ordre|valeur|fichier|image|impression|enregistreur|lecture|diagnostic|temporairement|intervalle|secondes|masse|prix|stockage|sondes|machine|mesures|trajet|dossier|vue|mobile|choisir|actuelle|aller|couche|consigne|chambre|plateau|buse|circulaire|invalide|complexe|archive|liaison|serveur|injoignable|identique|cinq|modifiables|empl)\b/i;
const SINGLE = new Set(['Pause', 'Retour', 'Lire', 'Actualiser', 'Configurer', 'Connecter', 'Importer', 'Télécharger', 'Supprimer', 'Restaurer', 'Annuler', 'Fermer', 'Enregistrer', 'Choisir', 'Ajouter', 'Arrêter', 'Reprendre', 'Allumer', 'Éteindre', 'Détails', 'Corbeille', 'Favoris', 'Plateau', 'Chambre', 'Buse', 'Bobine', 'Connexion', 'Historique', 'Relecture', 'Timelapses', 'Matières', 'Calibrations', 'Diagnostic', 'Automatisations', 'Bibliothèque', 'Notes', 'Sonde', 'Mesure', 'Consigne', 'Restant', 'Écoulé', 'Couches', 'Impression', 'Caméra', 'Thème', 'Clair', 'Sombre', 'Système', 'Prix', 'Masse', 'Marque', 'Couleur', 'Type', 'Durée', 'Coût', 'Source', 'Vitesse', 'Chronologie', 'Profil', 'Pièce', 'Fichier', 'Fichiers', 'Version', 'Versions', 'Lancer', 'Jeton', 'Inconnu', 'Inconnue', 'Aujourd’hui', 'Hier', 'Matière', 'Marquer', 'Résultat', 'Réussie', 'Ratée', 'Partielle', 'Valider', 'Copier', 'Ouvrir', 'Masquer', 'Afficher', 'Suivant', 'Précédent', 'Exporter', 'Tous', 'Aucun', 'Aucune', 'Oui', 'Non']);

function isFrench(text) {
  const plain = text.replace(/\{\d+\}/g, ' ').trim();
  if (!/[A-Za-zÀ-ÿ]{2,}/.test(plain)) return false;
  if (/^[#.][\w-]/.test(plain) || /^[\w-]+(\.[\w-]+)+$/.test(plain) || /^\/[\w/.-]*$/.test(plain) || /^https?:/.test(plain)) return false;
  if (/^[\w.-]+$/.test(plain) && !SINGLE.has(plain) && !ACCENT.test(plain)) return false;
  if (/[{};=]|=>|\(\)/.test(plain) && !ACCENT.test(plain)) return false;
  return ACCENT.test(plain) || FRENCH.test(plain) || SINGLE.has(plain);
}

function pieces(markup) {
  const out = [];
  for (const m of markup.matchAll(/\b(?:placeholder|aria-label|title|alt|data-label)="([^"]*)"/g)) out.push(m[1]);
  for (const part of markup.split(/<[^>]*>/)) out.push(part);
  return out;
}

function keysFrom(text) {
  const keys = [];
  for (const piece of pieces(text)) {
    let n = 0;
    let key = piece.replace(/\u0000/g, () => `{${n++}}`).replace(/\s+/g, ' ').trim();
    key = key.replace(/&nbsp;/g, ' ').replace(/&amp;/g, '&');
    // Multi-line texts are files written into exports, not interface text.
    if (isFrench(key) && !key.includes('\\n')) keys.push(key);
  }
  return keys;
}

const keys = new Set();
const add = text => keysFrom(text).forEach(k => keys.add(k));

for (const name of readdirSync(STATIC)) {
  if (name.startsWith('i18n')) continue;
  const path = join(STATIC, name), source = readFileSync(path, 'utf8');
  if (name.endsWith('.html')) {
    add(source.replace(/<script[\s\S]*?<\/script>|<style[\s\S]*?<\/style>|<symbol[\s\S]*?<\/symbol>/g, ''));
    continue;
  }
  if (!/\.m?js$/.test(name)) continue;
  const tree = acorn.parse(source, {ecmaVersion: 'latest', sourceType: name.endsWith('.mjs') ? 'module' : 'script'});
  walk.full(tree, node => {
    if (node.type === 'Literal' && typeof node.value === 'string') add(node.value);
    if (node.type === 'TemplateLiteral') add(node.quasis.map(q => q.value.cooked ?? q.value.raw).join(HOLE));
  });
}

// Server strings that reach the interface: errors, alerts, diagnostics labels.
// agent.py holds the AI tool contract, translated separately.
for (const name of readdirSync(join(ROOT, 'app')).filter(n => n.endsWith('.py') && n !== 'agent.py')) {
  const source = readFileSync(join(ROOT, 'app', name), 'utf8').replace(/^\s*#.*$/gm, '').replace(/"""[\s\S]*?"""/g, '');
  for (const m of source.matchAll(/(?<![\w])(f?)(['"])((?:\\.|(?!\2)[^\\\n])*)\2/g)) {
    add(m[1] ? m[3].replace(/\{[^{}]*\}/g, HOLE) : m[3]);
  }
}
for (const extra of [
  '{0} : modèle pas encore vérifié sur une vraie machine, Vitrous reste en surveillance. Voir ATELIER_UNVERIFIED_CONTROL dans la configuration.',
  'Envoie un 3MF avec une seule plaque déjà tranchée pour la {0}.',
  'Ce périphérique n’est pas une imprimante prise en charge ({0}).',
]) keys.add(extra);

process.stdout.write(JSON.stringify([...keys].sort((a, b) => a.localeCompare(b, 'fr')), null, 1) + '\n');
