"""Regression checks for activity and review states absent from the empty dashboard."""
from pathlib import Path
import shutil
import subprocess

import pytest


@pytest.mark.skipif(not shutil.which("node"), reason="Node is needed for the browser translation module")
def test_workspace_terms_and_activity_titles():
    locale = Path(__file__).resolve().parents[2] / "src/freight_agent/web/static/pages/locale.js"
    subprocess.run(["node", "-e", """
const assert = require('node:assert/strict');
global.window={freightSession:{timezone:'Asia/Baku'}};
global.location={search:''};
global.document={documentElement:{lang:'en'}};
require(process.argv[1]);
const {text,dateLabel,activityTitle}=window.FreightLocale;
for(const lang of ['az','ru']){
  document.documentElement.lang=lang;
  for(const term of ['Quotation is ready for your review','Review extraction summary',
    'Action required','Only items that need your input','Ready for approval',
    'Supplier reply processed','Superseded after supplier reply','Created','View supplier correspondence',
    'Supplier-provided quotation; not independently verified',
    'Review incoming quotation email and replies. Opening this workspace does not synchronize Gmail.'])
    assert.notEqual(text(term),term);
  assert.equal(activityTitle({id:'proposal-x',title:'Price.jpeg · Supplier Directory'}),
    'Price.jpeg · '+text('Supplier Directory'));
  assert.equal(activityTitle({id:'mail-x',title:'Created'}),'Created');
  assert.equal(activityTitle({id:'event-x',title:'Created'}),text('Created'));
}
document.documentElement.lang='az';
assert.equal(dateLabel('2026-12-15T18:59:00Z',true),'15.12.2026 22:59');
document.documentElement.lang='en';
assert.equal(text('Action required'),'Action required');
""", str(locale)], check=True)
