const OVERRIDES = {
  "AI-NLP Lab": "NLP",
  "Neural network and deep learning": "NN",
  "Reinforcement Learning": "RL",
  "Cloud Computing": "CC",
  "Data structure": "DS",
  "Software Engineering": "SE",
  "Organizational Behaviour": "OB",
  "Total Quality Management": "TQM",
  "Semantic Web": "SW",
  Devops: "DO",
  "Devops lab": "DO",
  Java: "JV",
  "Java Lab": "JV",
  "All Subjects": "ALL",
};

/** Short badge text for a subject, e.g. "CN Notes" -> "CN". */
export function subjectCode(key) {
  if (OVERRIDES[key]) return OVERRIDES[key];
  const first = (key || "").split(/\s+/)[0].replace(/[^A-Za-z0-9]/g, "");
  if (first && first === first.toUpperCase() && first.length <= 5) return first;
  const initials = (key || "")
    .split(/\s+/)
    .filter((w) => w && !/^(and|of|the|notes|lab)$/i.test(w))
    .map((w) => w[0].toUpperCase())
    .join("");
  return (initials || (key || "?").slice(0, 2).toUpperCase()).slice(0, 4);
}

const HUES = {
  "ai-data-science": 292,
  "networks-security": 222,
  "core-cs-systems": 162,
  "management-electives": 28,
};

export function categoryHue(categoryId) {
  return HUES[categoryId] ?? 250;
}

export function indexSubjects(categories) {
  const byKey = {};
  for (const cat of categories || []) {
    for (const s of cat.subjects) byKey[s.key] = { ...s, categoryId: cat.id, categoryLabel: cat.label, hue: categoryHue(cat.id) };
  }
  return byKey;
}

export const ALL_SUBJECTS = { key: "All Subjects", title: "All subjects", type: "Notes", hue: 250, categoryId: "all", categoryLabel: "Everything" };
