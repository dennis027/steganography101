import { hashBytes, md5, sha1, sha256, sha512 } from './hash';

const enc = (s: string) => new TextEncoder().encode(s);

describe('md5 (RFC 1321 test suite)', () => {
  const cases: [string, string][] = [
    ['', 'd41d8cd98f00b204e9800998ecf8427e'],
    ['a', '0cc175b9c0f1b6a831c399e269772661'],
    ['abc', '900150983cd24fb0d6963f7d28e17f72'],
    ['message digest', 'f96b697d7cb7938d525a2f31aaf161d0'],
    ['abcdefghijklmnopqrstuvwxyz', 'c3fcd3d76192e4007dfb496cca67e13b'],
    ['12345678901234567890123456789012345678901234567890123456789012345678901234567890',
      '57edf4a22be3c955ac49da2e2107b67a'],
  ];
  for (const [input, want] of cases) {
    it(`hashes "${input.slice(0, 12)}"`, () => expect(md5(enc(input))).toBe(want));
  }
  it('handles the 55/56/64-byte padding boundaries', () => {
    expect(md5(enc('a'.repeat(55)))).toBe('ef1772b6dff9a122358552954ad0df65');
    expect(md5(enc('a'.repeat(56)))).toBe('3b0c8ac703f828b04c6c197006d17218');
    expect(md5(enc('a'.repeat(64)))).toBe('014842d480b571495a4a0363793f7367');
  });
});

describe('hashBytes', () => {
  it('computes the SHA family with WebCrypto', async () => {
    const h = await hashBytes(enc('abc'));
    expect(h.sha1).toBe('a9993e364706816aba3e25717850c26c9cd0d89d');
    expect(h.sha256).toBe('ba7816bf8f01cfea414140de5dae2223b00361a396177a9cb410ff61f20015ad');
    expect(h.sha512.slice(0, 16)).toBe('ddaf35a193617aba');
  });
});

describe('fallback SHA (no WebCrypto)', () => {
  const vectors: [number, string, string, string][] = [
    [0, 'da39a3ee5e6b4b0d3255bfef95601890afd80709', 'e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855',
      'cf83e1357eefb8bdf1542850d66d8007d620e4050b5715dc83f4a921d36ce9ce47d0d13c5d85f2b0ff8318d2877eec2f63b931bd47417a81a538327af927da3e'],
    [3, 'a9993e364706816aba3e25717850c26c9cd0d89d', 'ba7816bf8f01cfea414140de5dae2223b00361a396177a9cb410ff61f20015ad',
      'ddaf35a193617abacc417349ae20413112e6fa4e89a97ea20a9eeee64b55d39a2192992a274fc1a836ba3c23a3feebbd454d4423643ce80e2a9ac94fa54ca49f'],
    [55, 'c1c8bbdc22796e28c0e15163d20899b65621d65a', '9f4390f8d30c2dd92ec9f095b65e2b9ae9b0a925a5258e241c9f1e910f734318',
      'b0220c772cbf6c1822e2cb38a437d0e1d58772417a4bbb21c961364f8b6143e05aa6316dca8d1d7b19e16448419076395f6086cb55101fbd6d5497b148e1745f'],
    [56, 'c2db330f6083854c99d4b5bfb6e8f29f201be699', 'b35439a4ac6f0948b6d6f9e3c6af0f5f590ce20f1bde7090ef7970686ec6738a',
      '962b64aae357d2a4fee3ded8b539bdc9d325081822b0bfc55583133aab44f18bafe11d72a7ae16c79ce2ba620ae2242d5144809161945f1367f41b3972e26e04'],
    [111, 'ac877859d427d9192054eea8feb3b8a403ef83a5', '6374f73208854473827f6f6a3f43b1f53eaa3b82c21c1a6d69a2110b2a79baad',
      'fa9121c7b32b9e01733d034cfc78cbf67f926c7ed83e82200ef86818196921760b4beff48404df811b953828274461673c68d04e297b0eb7b2b4d60fc6b566a2'],
    [112, '689993727ba37386bb032495e9dbdfb4dd1ba744', 'f54353008a2553262ecdc4a34749563ba0950e8b0fc8652780b0a614b99683c1',
      'c01d080efd492776a1c43bd23dd99d0a2e626d481e16782e75d54c2503b5dc32bd05f0f1ba33e568b88fd2d970929b719ecbb152f58f130a407c8830604b70ca'],
    [200, 'e61cfffe0d9195a525fc6cf06ca2d77119c24a40', 'c2a908d98f5df987ade41b5fce213067efbcc21ef2240212a41e54b5e7c28ae5',
      '4b11459c33f52a22ee8236782714c150a3b2c60994e9acee17fe68947a3e6789f31e7668394592da7bef827cddca88c4e6f86e4df7ed1ae6cba71f3e98faee9f'],
  ];
  for (const [n, s1, s256, s512] of vectors) {
    it(`matches FIPS 180-4 at ${n} bytes`, () => {
      const m = n === 3 ? enc('abc') : enc('a'.repeat(n));
      expect(sha1(m)).toBe(s1);
      expect(sha256(m)).toBe(s256);
      expect(sha512(m)).toBe(s512);
    });
  }
});
