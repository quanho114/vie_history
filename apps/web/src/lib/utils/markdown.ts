function isTableLikeLine(line: string): boolean {
  const trimmed = line.trim();
  return trimmed.startsWith("|") && trimmed.endsWith("|") && (trimmed.match(/\|/g)?.length ?? 0) >= 3;
}

function isSeparatorLine(line: string): boolean {
  return /^\s*\|?\s*:?-{3,}:?\s*(\|\s*:?-{3,}:?\s*)+\|?\s*$/.test(line);
}

function columnCount(line: string): number {
  return line
    .trim()
    .replace(/^\|/, "")
    .replace(/\|$/, "")
    .split("|").length;
}

function separatorFor(columns: number): string {
  return `| ${Array.from({ length: Math.max(columns, 1) }, () => "---").join(" | ")} |`;
}

function repairTableBlocks(content: string): string {
  const lines = content.split("\n");
  const repaired: string[] = [];

  for (let index = 0; index < lines.length; index += 1) {
    const line = lines[index];
    if (!isTableLikeLine(line)) {
      repaired.push(line);
      continue;
    }

    const block: string[] = [line];
    while (index + 1 < lines.length && isTableLikeLine(lines[index + 1])) {
      index += 1;
      block.push(lines[index]);
    }

    if (block.length >= 2 && !isSeparatorLine(block[1])) {
      block.splice(1, 0, separatorFor(columnCount(block[0])));
    }

    repaired.push(...block);
  }

  return repaired.join("\n");
}

export function normalizeMarkdownTables(content: string): string {
  const expandedRows = content.replace(/\|\s+(?=\|)/g, "|\n");
  return repairTableBlocks(expandedRows);
}
