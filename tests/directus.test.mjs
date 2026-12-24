import test from 'node:test';
import assert from 'node:assert/strict';
import extension, { allowed } from '../src/game/admin/directus/directus-extension-pazuani-endpoint/index.js';

test('game access is enforced server-side even without Studio', () => {
  assert.equal(extension.id, 'pazuani');
  for(const role of ['guest', undefined]) {
    assert.equal(allowed(role,'GET','characters'),false);
    assert.equal(allowed(role,'POST','characters'),false);
  }
  for(const route of ['players','player','friends','gifts','gacha-config','chara-boost','player-state']) {
    assert.equal(allowed('editor','GET',route),false);
    assert.equal(allowed('editor','POST',route),false);
    assert.equal(allowed('admin','GET',route),true);
  }
  for(const route of ['characters','items','skills','specials','stories']) {
    assert.equal(allowed('editor','GET',route),true);
    assert.equal(allowed('editor','POST',route),true);
  }
  for(const route of ['../players','characters/../player','%2Fplayer','private','users','/items']) {
    assert.equal(allowed('admin','GET',route),false);
  }
  assert.equal(allowed('admin','DELETE','characters'),false);
  assert.equal(allowed('editor','GET','resources/model/15/avatar'),true);
  assert.equal(allowed('editor','POST','resources/model/15/avatar'),false);
});
