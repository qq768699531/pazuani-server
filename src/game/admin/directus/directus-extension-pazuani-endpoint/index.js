import { readFileSync } from 'node:fs';
import { join } from 'node:path';

const definitions = /^(?:characters(?:\/[0-9]+(?:\/(?:avatar|portrait))?)?|studio-versions|character-versions|image-versions|attribute-icons\/[0-9]+|special-types\/[0-9]+\/icon|resources(?:\/model\/[0-9]+\/(?:avatar|portrait))?|stars(?:\/[0-9]+)?|atlas)$/;
const management = new Set(('friends players player player-state player-instances player-formation player-tutorial player-withdraw-deletion ' +
  'player-section player-instance mail-edit chara-boost gifts login-rewards').split(' '));

export function allowed(access, method, route) {
  if (!['admin', 'editor'].includes(access) || !['GET', 'POST'].includes(method)) return false;
  if (method === 'GET' && definitions.test(route)) return true;
  return access === 'admin' && (management.has(route) || (method==='GET' && route==='gacha-pools'));
}

export default {
  id: 'pazuani',
  handler(router, { env }) {
    const read = name => readFileSync(join(env.PAZUANI_PRIVATE, name), 'utf8').replace(/^\uFEFF/, '').trim();
    const game = JSON.parse(read('listeners.json'));
    const key = read('wiki-gateway.key');
    if (game.bind !== '127.0.0.1' || key.length < 50) throw Error('Invalid game gateway configuration');
    const origin = new URL(game.public_origin);
    const access = req => {
      const actor = req.accountability;
      if (!actor?.user) return 'guest';
      if (actor.admin) return 'admin';
      if (env.PAZUANI_MANAGER_ROLE && actor.role === env.PAZUANI_MANAGER_ROLE) return 'admin';
      return env.PAZUANI_EDITOR_ROLE && actor.role === env.PAZUANI_EDITOR_ROLE ? 'editor' : 'guest';
    };

    async function forward(req, res, path) {
      const headers = { Host: origin.host, 'X-Real-IP': req.get('X-Real-IP') || '127.0.0.1',
        'X-Forwarded-Proto': origin.protocol.slice(0, -1), 'X-Pazuani-Gateway': key };
      const write = req.method === 'POST';
      if (write) {
        if (req.get('Origin') !== new URL(env.PUBLIC_URL).origin || !req.is('application/json'))
          return res.sendStatus(403);
        headers.Origin = origin.origin;
        headers['Content-Type'] = 'application/json';
      }
      const url = new URL('http://127.0.0.1:' + (game.port || 80) + '/admin/' + path);
      if (!write) url.search = new URL(req.originalUrl, 'http://127.0.0.1').search;
      // Directus reserves filter for its structured query language.
      if (path==='api/atlas' && url.searchParams.has('resource_state')) {
        const modes=url.searchParams.getAll('resource_state');
        if(modes.length!==1 || url.searchParams.has('filter')) return res.sendStatus(400);
        url.searchParams.set('filter',modes[0]);
        url.searchParams.delete('resource_state');
      }
      try {
        const { request } = await import('node:http');
        const upstream = request(url, { method: req.method, headers, signal: AbortSignal.timeout(55000) }, response => {
          res.status(response.statusCode);
          for (const name of ['content-type','cache-control','etag','content-security-policy']) {
            if (response.headers[name]) res.set(name, response.headers[name]);
          }
          if (!response.headers['cache-control']) res.set('Cache-Control', 'private, no-store');
          response.on('error', () => res.destroy()).pipe(res);
        });
        upstream.on('error', () => res.headersSent ? res.destroy() : res.status(502).json({ error: '游戏服务暂时不可用' }));
        upstream.end(write ? JSON.stringify(req.body) : undefined);
      } catch {
        res.sendStatus(502);
      }
    }

    router.get('/access', (req, res) => res.set('Cache-Control','no-store').json({ access: access(req) }));
    router.get('/catalog', (req, res) => forward(req, res, ''));
    router.get('/catalog/:id/:part', (req, res) => {
      const { id, part } = req.params;
      if (!/^[1-9][0-9]{0,9}$/.test(id) || !['avatar','portrait'].includes(part)) return res.sendStatus(404);
      return forward(req, res, 'catalog/' + id + '/' + part);
    });
    router.use('/api', (req, res) => {
      const route = req.path.slice(1);
      if (!allowed(access(req), req.method, route)) return res.status(403).json({ error: '需要相应的游戏管理权限' });
      return forward(req, res, 'api/' + route);
    });
  },
};
