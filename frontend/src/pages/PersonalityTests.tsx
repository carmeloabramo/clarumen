export default function PersonalityTests() {
  const tests = [
    { name: 'Myers-Briggs (MBTI)', description: '16 personality types based on cognitive preferences.' },
    { name: 'DISC', description: 'Dominance, Influence, Steadiness, Conscientiousness.' },
    { name: 'Big Five (OCEAN)', description: 'Openness, Conscientiousness, Extraversion, Agreeableness, Neuroticism.' },
    { name: 'Enneagram', description: '9 personality types with motivations and fears.' },
    { name: 'CliftonStrengths', description: 'Identifies your top natural talent themes.' },
  ]

  return (
    <div className="p-6 max-w-3xl mx-auto">
      <h1 className="text-2xl font-semibold mb-1">Personality tests</h1>
      <p className="text-sm text-neutral-500 mb-8">
        Coming soon — guided personality assessments to enrich your career strategy.
      </p>
      <div className="grid gap-3">
        {tests.map((t) => (
          <div
            key={t.name}
            className="border border-neutral-200 rounded p-4 flex items-start justify-between gap-4 opacity-60"
          >
            <div>
              <div className="text-sm font-medium text-neutral-800">{t.name}</div>
              <div className="text-sm text-neutral-500 mt-0.5">{t.description}</div>
            </div>
            <span className="text-xs text-neutral-400 shrink-0 mt-0.5">Coming soon</span>
          </div>
        ))}
      </div>
    </div>
  )
}
