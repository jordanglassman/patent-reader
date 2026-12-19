// Visually checked against the printed drawings. Each space advances one PDF
// page. Commas separate figures sharing the same sheet. Never extrapolate
// to another PDF revision or assume figure numbers follow sheet numbers.
const reviewed = new Map<string, [number, string]>([
  // US12500000B2
  ['b9f5b95efd9fbafb07c6f932871386c182755c78c7cbc4081d9edf54b300a4b7', [3, '1 2 3 4 5 6 7 8 9 10 11']],
  // US12600000B2
  ['5f08158b2829a287eea9a5dc3f78b128c77164a6f82e12528a01e2c98f0c152b', [3, '1 2 3 4 5A 5B 5C 5D']],
  // US20020000001A1
  ['7e0926abc3707e2954a055b28ae3765fb0d6df46af077c876824e5602526c27d', [2, '1,2 3 4,5 6,7 8 9 10']],
  // US20030233309A1
  [
    'fa24126e8030e7bd0f1eb1bfa07b999dac29a89b76be917eaa788f62878e83ac',
    [2, '1 2 3 4 5 6 7 8 9 10,11 12,13,14'],
  ],
  // US20040000001A1
  ['a38dc649be73a31960264653bb8e6883162491bcb279b7efe596c7a1bf53fb95', [2, '1 2,3 4 5,6']],
  // US20050000001A1
  [
    '9a39d07495bedb1436d89a965d0f8fd89e8460b4472b75749a05561c3de69f83',
    [2, '1,2 3,4,5 6,7,8 9,10 11,12,13 14 15 16,17 18 19,20'],
  ],
  // US20230008565A1
  [
    'd02f762030e5d1981688bdd0938430703bddf0786381d9b15724b5f5ccb88f8c',
    [
      2,
      '1 2 3 4 5 6 7 8 9 10 11A,11B 12 13A,13B 14 15 16 17 18 19A 19B 20 21 22 23 24 25 26A,26B,26C 27,28 29,30 31 32 33 34A,34B 35 36 37 38 39 40 41 42 43 44 45 46 47 48 49 50 51 52 53 54 55',
    ],
  ],
  // US20230176187A1
  [
    '15d584823d6716d06f7cd91b1b69ae04149bf73d2bbae28f5145922d3687036e',
    [2, '1 2 3 4 5 6 7 8 9 10 11 12 13 14'],
  ],
  // US20250062032A1
  ['fa3b6b1b8c85530032b768d58b06a46169099bcfdbb82a78bd0af573647c1cad', [2, '1 2 3 4 5 6 7 8 9 10 11']],
  // US20260384463A1
  ['46857a7bc8a4728ed9be48510e9b055d6a1044d73d09ac0a49e7fdaca7c27ef7', [2, '1 2 3']],
  // US20260384463A1 hosted PDF, identical page 2–4 PNG and pixel hashes.
  ['8cb87e16f7ab029d3164784439db56dca38914da07375ea57245005fb389d651', [2, '1 2 3']],
  // US20260100000A1
  [
    'd374fe796640f0399f4423d25c9fa100c67b443c150398f9009f4463eeb24a54',
    [2, '1A 1B 1C 1D 2A,2B 3A,3B 4 5A,5B 6 7A,7B,7C 8 9'],
  ],
  // US8326735B2
  ['cfb95f832eca55a0b74560f39b581eaa959e05d99c7202803d2a5204fb90100e', [2, '1 2 3 4 5 6']],
  // US8734792B2
  [
    'bebcdf04dea49b997b9ac94984ff088581f22e5589ce68af8de5566b3da3af88',
    [5, '1 2 3 4 5 6 7 8 9 10 11 12 13 14 15 16 17 18 19 20 21 22 23'],
  ],
])

export function reviewedFigures(digest: string | undefined, page: number): string[] {
  const entry = digest && reviewed.get(digest)
  if (!entry) return []
  const [first, labels] = entry
  return labels.split(' ')[page - first]?.split(',') ?? []
}
