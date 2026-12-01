// Report screenshots: on CI they go to the test's own output folder (test-results), never into
// dev-reports (which is not in the repository); locally they land in the report's screens folder.
import {test} from '@playwright/test';

export function shotPath(name, folder = 'final-2') {
  return process.env.CI ? test.info().outputPath(name) : `../dev-reports/${folder}/screens/${name}`;
}
