//! numpy's `default_rng(seed)` (`SeedSequence` + PCG64 XSL-RR) for the draws the scene generators use:
//! `random()`, `integers(low, high)` on the 32-bit Lemire path and `choice(.., p=..)`. Bit-equal to numpy 2.x.

const INIT_A: u32 = 0x43b0_d7e5;
const MULT_A: u32 = 0x931e_8875;
const INIT_B: u32 = 0x8b51_f9dd;
const MULT_B: u32 = 0x58f3_8ded;
const MIX_L: u32 = 0xca01_f9dd;
const MIX_R: u32 = 0x4973_f715;
const PCG_MULT: u128 = 0x2360_ED05_1FC6_5DA4_4385_DF64_9FCC_F645;

fn hashmix(value: u32, hash_const: &mut u32) -> u32 {
    let mut v = value ^ *hash_const;
    *hash_const = hash_const.wrapping_mul(MULT_A);
    v = v.wrapping_mul(*hash_const);
    v ^ (v >> 16)
}

fn mix(x: u32, y: u32) -> u32 {
    let r = MIX_L.wrapping_mul(x).wrapping_sub(MIX_R.wrapping_mul(y));
    r ^ (r >> 16)
}

/// `SeedSequence(seed).generate_state(4, uint64)` for an integer seed.
fn seed_state(seed: u64) -> [u64; 4] {
    let entropy: Vec<u32> = if seed >> 32 == 0 { vec![seed as u32] } else { vec![seed as u32, (seed >> 32) as u32] };
    let mut hc = INIT_A;
    let mut pool = [0_u32; 4];
    for (i, slot) in pool.iter_mut().enumerate() {
        *slot = hashmix(entropy.get(i).copied().unwrap_or(0), &mut hc);
    }
    for src in 0..4 {
        for dst in 0..4 {
            if src != dst {
                let h = hashmix(pool.get(src).copied().unwrap_or(0), &mut hc);
                if let Some(d) = pool.get_mut(dst) {
                    *d = mix(*d, h);
                }
            }
        }
    }
    for &e in entropy.iter().skip(4) {
        for d in &mut pool {
            *d = mix(*d, hashmix(e, &mut hc));
        }
    }
    let mut hb = INIT_B;
    let words: Vec<u32> = pool
        .iter()
        .cycle()
        .take(8)
        .map(|&p| {
            let mut v = p ^ hb;
            hb = hb.wrapping_mul(MULT_B);
            v = v.wrapping_mul(hb);
            v ^ (v >> 16)
        })
        .collect();
    let mut out = [0_u64; 4];
    for (o, pair) in out.iter_mut().zip(words.chunks(2)) {
        *o = u64::from(pair.first().copied().unwrap_or(0)) | (u64::from(pair.get(1).copied().unwrap_or(0)) << 32);
    }
    out
}

/// A seeded generator equal to `numpy.random.default_rng(seed)`.
#[derive(Clone, Debug)]
pub struct Rng {
    state: u128,
    inc: u128,
    spare: Option<u32>,
}

impl Rng {
    /// `default_rng(seed)`.
    #[must_use]
    pub fn new(seed: u64) -> Self {
        let [a, b, c, d] = seed_state(seed);
        let init = (u128::from(a) << 64) | u128::from(b);
        let inc = (((u128::from(c) << 64) | u128::from(d)) << 1) | 1;
        let mut rng = Self { state: 0, inc, spare: None };
        rng.step();
        rng.state = rng.state.wrapping_add(init);
        rng.step();
        rng
    }

    fn step(&mut self) {
        self.state = self.state.wrapping_mul(PCG_MULT).wrapping_add(self.inc);
    }

    /// The next 64 bits.
    pub fn next_u64(&mut self) -> u64 {
        self.step();
        let folded = ((self.state >> 64) as u64) ^ (self.state as u64);
        folded.rotate_right((self.state >> 122) as u32)
    }

    fn next_u32(&mut self) -> u32 {
        if let Some(v) = self.spare.take() {
            return v;
        }
        let x = self.next_u64();
        self.spare = Some((x >> 32) as u32);
        x as u32
    }

    /// `rng.random()`: a double in [0, 1).
    pub fn random(&mut self) -> f64 {
        (self.next_u64() >> 11) as f64 * (1.0 / 9_007_199_254_740_992.0)
    }

    /// `rng.integers(low, high)` (one value; `high` exclusive; range below 2^32).
    pub fn integers(&mut self, low: i64, high: i64) -> i64 {
        let span = u64::try_from(high - low - 1).unwrap_or(0);
        if span == 0 {
            return low;
        }
        let excl = span + 1;
        let mut m = u64::from(self.next_u32()) * excl;
        if (m & 0xFFFF_FFFF) < excl {
            let threshold = (u64::from(u32::MAX) - span) % excl;
            while (m & 0xFFFF_FFFF) < threshold {
                m = u64::from(self.next_u32()) * excl;
            }
        }
        low + (m >> 32) as i64
    }

    /// `rng.integers(low, high, count)`.
    pub fn integers_vec(&mut self, low: i64, high: i64, count: usize) -> Vec<i64> {
        (0..count).map(|_| self.integers(low, high)).collect()
    }

    /// `rng.choice(values, count, p=p)` (with replacement): the cumulative sum is normalised by its last
    /// entry and searched with side `right`.
    pub fn choice(&mut self, values: &[i64], count: usize, p: &[f64]) -> Vec<i64> {
        let mut cdf: Vec<f64> = p
            .iter()
            .scan(0.0, |acc, &x| {
                *acc += x;
                Some(*acc)
            })
            .collect();
        let last = cdf.last().copied().unwrap_or(1.0);
        for c in &mut cdf {
            *c /= last;
        }
        (0..count)
            .map(|_| {
                let u = self.random();
                let idx = cdf.partition_point(|&c| c <= u);
                values.get(idx).copied().unwrap_or(0)
            })
            .collect()
    }
}
