const TICKER_COMPANY_HINTS = {
  msft: ["microsoft", "msft"],
  aapl: ["apple", "aapl"],
  infy: ["infosys", "infy"],
  tcs: ["tata", "consultancy", "tcs"],
  wipro: ["wipro"],
  hcl: ["hcl", "hcltech"],
};

const STOP_WORDS = new Set([
  "pdf", "fy", "fy23", "fy24", "fy25", "fy26", "q1", "q2", "q3", "q4",
  "10k", "10q", "10", "ar", "annual", "report", "financial", "statements",
  "statement", "filing", "limited", "ltd", "inc", "corp", "corporation",
  "company", "global", "technologies", "mock", "red", "flag", "test",
  "audit", "forensic", "analysis", "and", "the", "for", "of",
]);

function tokenize(text) {
  return String(text || "")
    .toLowerCase()
    .replace(/[^a-z0-9]+/g, " ")
    .split(/\s+/)
    .filter((tok) => tok.length >= 2 && !/^\d+$/.test(tok) && !STOP_WORDS.has(tok));
}

/**
 * Find the best matching research session for an uploaded filename based on
 * company name, ticker aliases, and session title tokens.
 */
export function findMatchingSessionId(filename, sessions = [], preferredSessionId = "") {
  if (!filename || !Array.isArray(sessions) || sessions.length === 0) {
    return "";
  }

  const rawTokens = tokenize(filename);
  if (rawTokens.length === 0) return "";

  const expandedTokens = new Set(rawTokens);
  for (const tok of rawTokens) {
    for (const [ticker, aliases] of Object.entries(TICKER_COMPANY_HINTS)) {
      if (tok === ticker || aliases.includes(tok)) {
        aliases.forEach((a) => expandedTokens.add(a));
      }
    }
  }

  let bestId = "";
  let bestScore = 0;

  for (const session of sessions) {
    if (!session?.id) continue;
    const companyTokens = new Set(tokenize(session.company));
    const titleTokens = new Set(tokenize(session.title));

    let score = 0;
    for (const tok of expandedTokens) {
      if (companyTokens.has(tok)) score += 3;
      else if (titleTokens.has(tok)) score += 2;
    }

    if (
      score > bestScore ||
      (score > 0 && score === bestScore && session.id === preferredSessionId)
    ) {
      bestScore = score;
      bestId = session.id;
    }
  }

  return bestScore > 0 ? bestId : "";
}
