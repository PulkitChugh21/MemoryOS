export const DEFAULT_SUPPORTED_CATEGORIES: Record<string, string[]> = {
  documents: ['.pdf', '.docx', '.pptx', '.md', '.txt', '.csv'],
  code: [
    '.py', '.js', '.ts', '.jsx', '.tsx', '.go', '.java', '.rs', '.c', '.cpp', '.h',
    '.r', '.rb', '.php', '.swift', '.kt', '.sql', '.sh',
  ],
  web_and_data: ['.html', '.css', '.json', '.xml', '.yaml', '.yml', '.toml'],
  config_and_logs: ['.cfg', '.ini', '.log', '.env.example', '.gitignore', '.dockerfile', '.makefile'],
};

export const DEFAULT_SUPPORTED_EXTENSIONS: string[] = Object.values(DEFAULT_SUPPORTED_CATEGORIES).flat();

export const MAX_FILE_SIZE_BYTES = 10 * 1024 * 1024; // 10 MB

export function formatBytes(bytes: number): string {
  if (!bytes || bytes <= 0) return '0 B';
  const k = 1024;
  const sizes = ['B', 'KB', 'MB', 'GB'];
  const i = Math.floor(Math.log(bytes) / Math.log(k));
  return `${parseFloat((bytes / Math.pow(k, i)).toFixed(1))} ${sizes[i]}`;
}

export function getFileIcon(filename: string): string {
  const ext = filename.split('.').pop()?.toLowerCase() || '';
  const icons: Record<string, string> = {
    pdf: '📕',
    docx: '📘',
    pptx: '📽️',
    py: '🐍',
    js: '⚡',
    ts: '💠',
    tsx: '⚛️',
    jsx: '⚛️',
    json: '📋',
    md: '📄',
    txt: '📝',
    csv: '📊',
    html: '🌐',
    css: '🎨',
    sql: '🗄️',
    yaml: '⚙️',
    yml: '⚙️',
    toml: '⚙️',
    go: '🔵',
    java: '☕',
    rs: '🦀',
    c: '©️',
    cpp: '➕',
    h: '📑',
    sh: '🖥️',
    xml: '📰',
    env: '🔒',
    log: '📜',
    rb: '💎',
    php: '🐘',
    swift: '🐦',
    kt: '🟣',
    r: '📈',
  };
  return icons[ext] || '📁';
}

export function validateClientFile(
  file: File,
  allowedExtensions: string[] = DEFAULT_SUPPORTED_EXTENSIONS
): string | null {
  if (file.size <= 0) return `File '${file.name}' is empty.`;
  if (file.size > MAX_FILE_SIZE_BYTES) return `File '${file.name}' is too large. Maximum size is 10MB.`;

  const lowerName = file.name.toLowerCase();
  const dotIdx = lowerName.lastIndexOf('.');
  const ext = dotIdx !== -1 ? lowerName.slice(dotIdx) : '';

  if (ext === '.doc') {
    return "Legacy '.doc' format is not supported. Please convert to '.docx' or '.pdf' and try again.";
  }
  if (ext === '.ppt') {
    return "Legacy '.ppt' format is not supported. Please convert to '.pptx' or '.pdf' and try again.";
  }

  const isCompoundAllowed = allowedExtensions.some(
    (a) => (a.match(/\./g) || []).length > 1 && lowerName.endsWith(a)
  );
  const isSpecialDotfile = ['.gitignore', 'dockerfile', 'makefile'].includes(lowerName);

  if (ext && !allowedExtensions.includes(ext) && !isCompoundAllowed && !isSpecialDotfile) {
    return `File type '${ext}' is not supported. Supported formats: text/code files, .pdf, .docx, and .pptx.`;
  }

  return null;
}
