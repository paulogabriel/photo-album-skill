// Interface language. The English text is the key; other languages come from a table.
const LANGS = ["en", "pt"];
let LANG = new URLSearchParams(location.search).get("lang");
if (!LANGS.includes(LANG)) { try { LANG = localStorage.getItem("lang"); } catch (e) {} }
if (!LANGS.includes(LANG)) LANG = "en";
const LOCALE = LANG === "pt" ? "pt-BR" : "en-US";
document.documentElement.lang = LOCALE;

const PT = {
  "PHOTO ALBUM": "ÁLBUM DE FOTOS",
  "Our Photos": "Nossas fotos",
  "Photo Album": "Álbum de Fotos",
  "Columns": "Colunas",
  "Explorer": "Explorador",
  "Path": "Caminho",
  "Settings": "Configurações",
  "Theme": "Tema",
  "Language": "Linguagem",
  "Play": "Assistir",
  "Open": "Abrir",
  "Back": "Voltar",
  "Forward": "Avançar",
  "Previous": "Anterior",
  "Next": "Próxima",
  "Slideshow": "Apresentação",
  "Full screen": "Tela cheia",
  "Exit full screen": "Sair da tela cheia",
  "Previous thumbnails": "Miniaturas anteriores",
  "Next thumbnails": "Próximas miniaturas",
  "Slideshow speed: {speed}x": "Velocidade da apresentação: {speed}x",
  "Collection": "Coleção",
  "Empty folder": "Pasta vazia",
  "Empty folder.": "Pasta vazia.",
  "Video": "Vídeo",
  "Document": "Documento",
  "PDF document": "Documento PDF",
  "Photo": "Foto",
  "Image": "Imagem",
  "Folder": "Pasta",
  "Folder {name}": "Pasta {name}",
  "See all": "Ver tudo",
  "Home": "Início",
  "This folder no longer exists. Go back to Home.": "Essa pasta não existe mais. Volte ao Início.",
  "This folder no longer exists.": "Essa pasta não existe mais.",
  "Couldn't open it. Check that the server is running on the Mac.": "Não consegui abrir. Confira se o servidor está ligado no Mac.",
  "Folders": "Pastas",
  "My collections": "Minhas coleções",
  "Recently viewed": "Visto recentemente",
  "No date": "Sem data",
  "Photos and videos": "Fotos e vídeos",
  "There are no photos to play here.": "Não há fotos aqui para assistir.",
  "Preparing video…": "Preparando vídeo…",
  "Preparing video… this may take a few seconds": "Preparando vídeo… pode levar alguns segundos",
  "Open PDF": "Abrir PDF",
  "{n} of {total}": "{n} de {total}",
  "Couldn't play it. Try another video.": "Não foi possível tocar. Tente outro vídeo.",
  "Couldn't convert it. Try another video.": "Não foi possível converter. Tente outro vídeo.",
  "Favorites": "Favoritos",
  "Icons": "Ícones",
  "Details": "Detalhes",
  "List": "Lista",
  "Search": "Pesquisar",
  "Search this folder": "Pesquisar nesta pasta",
  "Name": "Nome",
  "Date": "Data",
  "Date taken": "Data da foto",
  "Kind": "Tipo",
  "Up one folder": "Pasta acima",
  "Information": "Informações",
  "Created": "Criado",
  "Modified": "Modificado",
  "Dimensions": "Dimensões",
  "Open {name}": "Abrir {name}"
};

function t(text, values) {
  let out = LANG === "pt" && PT[text] || text;
  for (const key in values) out = out.replace(`{${key}}`, values[key]);
  return out;
}

const isoDate = iso => { const [y, m, d] = iso.split("-"); return LANG === "en" ? `${m}/${d}/${y}` : `${d}/${m}/${y}`; };

// text that is already written in the HTML
function translatePage() {
  if (LANG === "en") return;
  document.title = t(document.title);
  const walker = document.createTreeWalker(document.body, NodeFilter.SHOW_TEXT);
  for (let node; node = walker.nextNode();) {
    const text = node.textContent.trim();
    if (PT[text] && !node.parentElement.closest("script")) node.textContent = node.textContent.replace(text, PT[text]);
  }
  for (const n of document.querySelectorAll("[aria-label]")) n.setAttribute("aria-label", t(n.getAttribute("aria-label")));
}
