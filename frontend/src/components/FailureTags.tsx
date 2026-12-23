interface FailureTagsProps {
  tags: string[];
  emptyLabel?: string;
}

export function FailureTags({ tags, emptyLabel = "None" }: FailureTagsProps) {
  if (tags.length === 0) {
    return <span className="muted">{emptyLabel}</span>;
  }
  return (
    <ul className="tag-list" aria-label="Failure tags">
      {tags.map((tag) => (
        <li key={tag} className="tag">
          {tag}
        </li>
      ))}
    </ul>
  );
}
