// Follow the approved collapsed UI through visible controls, including Home's
// outer details panel. Never force-click a hidden activity to bypass the UI.
export async function openChemistryGroup(page, content) {
  const panel = page.locator('[data-profile-details="chemistry"]');
  if (await panel.count() && !(await panel.evaluate(el => el.open))) {
    await panel.locator(':scope > summary').click();
  }
  const groupId = await content.evaluate(el => el.closest('.chem-group').id);
  const group = page.locator(`[id="${groupId}"]`);
  if ((await group.getAttribute('data-open')) !== 'true') {
    await group.locator('.chevron-btn').click();
  }
}

export async function openChemistryActivity(page, row) {
  await openChemistryGroup(page, row);
  if (!(await row.evaluate(el => el.open))) await row.locator('summary').click();
}
