import assert from 'node:assert/strict';
import fs from 'node:fs';
import path from 'node:path';
import test from 'node:test';
import { fileURLToPath } from 'node:url';

const __dirname = path.dirname(fileURLToPath(import.meta.url));
const root = path.resolve(__dirname, '..');

function read(rel) {
  return fs.readFileSync(path.join(root, rel), 'utf8');
}

test('Frontend preserves canonical adaptation_presets and display_contract end-to-end', () => {
  const types = read('src/types/climate.ts');
  assert.ok(types.includes('adaptation_presets?: AdaptationPresets | null'));
  assert.ok(types.includes('display_contract?: DisplayContract | null'));
  assert.ok(types.includes('ppp_year?: number | null'));

  const ctx = read('src/context/ClimateDataContext.tsx');
  assert.ok(ctx.includes('adaptation_presets:   raw.adaptation_presets ?? null'));
  assert.ok(ctx.includes('display_contract:     raw.display_contract ?? null'));
  assert.ok(ctx.includes('ppp_year:'));

  const panels = read('src/components/MapPanels.tsx');
  assert.ok(panels.includes('primaryData?.adaptation_presets?.max_feasible'));
  assert.ok(panels.includes('primaryData?.display_contract?.ceiling_remaining_risk_note'));
  assert.ok(panels.includes('primaryData?.display_contract?.economic_scope_short'));

  const research = read('src/components/ResearchModule.tsx');
  assert.ok(research.includes('result?.display_contract?.economic_scope_short'));

  const mapMod = read('src/components/MapModule.tsx');
  assert.ok(mapMod.includes('primaryData?.display_contract?.economic_scope_short'));
  // Ensure MapModule hydrated: CityClimateData forwards all contract & vault fields
  assert.ok(mapMod.includes('country_vault: (data.country_vault'));
  assert.ok(mapMod.includes('ppp_price_level_ratio:'));
  assert.ok(mapMod.includes('ppp_year:'));
  assert.ok(mapMod.includes('adaptation_presets: (data.adaptation_presets'));
  assert.ok(mapMod.includes('display_contract: (data.display_contract'));
});

test('ResearchComponents has no duplicate pppTag or deathPct lines', () => {
  const rc = read('src/components/ResearchComponents.tsx');
  const pppMatches = rc.match(/const pppTag\s*=/g) ?? [];
  assert.equal(pppMatches.length, 1, `Expected 1 pppTag declaration, got ${pppMatches.length}`);
  const cohortMatches = rc.match(/\{c\.label\}: \{fmt\(c\.deathPct,/g) ?? [];
  assert.equal(cohortMatches.length, 1, `Expected 1 cohort % render, got ${cohortMatches.length}`);
  assert.ok(rc.includes('fmt(c.deathPct, 1)'));
});
