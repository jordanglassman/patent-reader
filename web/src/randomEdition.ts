import latestApplications from './latestApplications.json' with { type: "json" }

const latest = new Set(latestApplications)

export function pickEdition(choices: string[], random = Math.random) {
  const applications = choices.filter((id) => /A[19]$/.test(id))
  const grants = choices.filter((id) => !/A[19]$/.test(id))
  let pool = grants
  if (applications.length && (!grants.length || random() < 0.5)) {
    const recent = applications.filter((id) => latest.has(id))
    const older = applications.filter((id) => !latest.has(id))
    pool = recent.length && (!older.length || random() < 0.8) ? recent : older
  }
  return pool[Math.floor(random() * pool.length)]
}
