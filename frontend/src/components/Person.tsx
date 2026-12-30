/** 人名加头像字，用户名另起一行。 */
export function Person({ name, username }: { name: string; username?: string | null }) {
  return (
    <div className="obs-person">
      <span className="obs-avatar" aria-hidden="true">
        {name.slice(0, 1).toUpperCase()}
      </span>
      <div>
        <strong>{name}</strong>
        {username && username !== name && <small>{username}</small>}
      </div>
    </div>
  )
}
