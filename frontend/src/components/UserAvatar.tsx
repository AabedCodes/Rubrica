export function UserAvatar({ name }: { name: string }) {
  const initials = name.trim().split(/\s+/u).slice(0, 2).map((word) => Array.from(word)[0]).join("");
  return <span className="user-avatar" aria-hidden="true">{initials}</span>;
}
