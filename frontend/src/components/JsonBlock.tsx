interface JsonBlockProps {
  label: string;
  value: unknown;
  defaultOpen?: boolean;
}

function stringify(value: unknown): string {
  if (typeof value !== "string") {
    return JSON.stringify(value, null, 2);
  }
  // Raw model output is usually JSON text; pretty-print it when it parses.
  try {
    return JSON.stringify(JSON.parse(value), null, 2);
  } catch {
    return value;
  }
}

export function JsonBlock({ label, value, defaultOpen = false }: JsonBlockProps) {
  return (
    <details className="json-block" open={defaultOpen}>
      <summary>{label}</summary>
      <pre>{stringify(value)}</pre>
    </details>
  );
}
