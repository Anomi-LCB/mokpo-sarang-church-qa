use std::collections::HashMap;
use std::env;
use std::fs::{self, File};
use std::io::{self, BufRead, Read};
use std::path::{Path, PathBuf};
use std::sync::{Arc, Mutex};
use std::thread;
use std::time::Instant;

// ---- Pure Rust FIPS 180-4 SHA-256 (zero external crates) ----
const K: [u32; 64] = [
    0x428a2f98, 0x71374491, 0xb5c0fbcf, 0xe9b5dba5, 0x3956c25b, 0x59f111f1, 0x923f82a4, 0xab1c5ed5,
    0xd807aa98, 0x12835b01, 0x243185be, 0x550c7dc3, 0x72be5d74, 0x80deb1fe, 0x9bdc06a7, 0xc19bf174,
    0xe49b69c1, 0xefbe4786, 0x0fc19dc6, 0x240ca1cc, 0x2de92c6f, 0x4a7484aa, 0x5cb0a9dc, 0x76f988da,
    0x983e5152, 0xa831c66d, 0xb00327c8, 0xbf597fc7, 0xc6e00bf3, 0xd5a79147, 0x06ca6351, 0x14292967,
    0x27b70a85, 0x2e1b2138, 0x4d2c6dfc, 0x53380d13, 0x650a7354, 0x766a0abb, 0x81c2c92e, 0x92722c85,
    0xa2bfe8a1, 0xa81a664b, 0xc24b8b70, 0xc76c51a3, 0xd192e819, 0xd6990624, 0xf40e3585, 0x106aa070,
    0x19a4c116, 0x1e376c08, 0x2748774c, 0x34b0bcb5, 0x391c0cb3, 0x4ed8aa4a, 0x5b9cca4f, 0x682e6ff3,
    0x748f82ee, 0x78a5636f, 0x84c87814, 0x8cc70208, 0x90befffa, 0xa4506ceb, 0xbef9a3f7, 0xc67178f2,
];

struct Sha256 {
    state: [u32; 8],
    bitlen: u64,
    buffer: [u8; 64],
    buflen: usize,
}

impl Sha256 {
    fn new() -> Self {
        Self {
            state: [
                0x6a09e667, 0xbb67ae85, 0x3c6ef372, 0xa54ff53a,
                0x510e527f, 0x9b05688c, 0x1f83d9ab, 0x5be0cd19,
            ],
            bitlen: 0,
            buffer: [0u8; 64],
            buflen: 0,
        }
    }

    fn compress(&mut self, block: &[u8; 64]) {
        let mut w = [0u32; 64];
        for i in 0..16 {
            w[i] = u32::from_be_bytes([
                block[i * 4],
                block[i * 4 + 1],
                block[i * 4 + 2],
                block[i * 4 + 3],
            ]);
        }
        for i in 16..64 {
            let s0 = w[i - 15].rotate_right(7) ^ w[i - 15].rotate_right(18) ^ (w[i - 15] >> 3);
            let s1 = w[i - 2].rotate_right(17) ^ w[i - 2].rotate_right(19) ^ (w[i - 2] >> 10);
            w[i] = w[i - 16]
                .wrapping_add(s0)
                .wrapping_add(w[i - 7])
                .wrapping_add(s1);
        }
        let [mut a, mut b, mut c, mut d, mut e, mut f, mut g, mut h] = self.state;
        for i in 0..64 {
            let s1 = e.rotate_right(6) ^ e.rotate_right(11) ^ e.rotate_right(25);
            let ch = (e & f) ^ ((!e) & g);
            let temp1 = h
                .wrapping_add(s1)
                .wrapping_add(ch)
                .wrapping_add(K[i])
                .wrapping_add(w[i]);
            let s0 = a.rotate_right(2) ^ a.rotate_right(13) ^ a.rotate_right(22);
            let maj = (a & b) ^ (a & c) ^ (b & c);
            let temp2 = s0.wrapping_add(maj);

            h = g;
            g = f;
            f = e;
            e = d.wrapping_add(temp1);
            d = c;
            c = b;
            b = a;
            a = temp1.wrapping_add(temp2);
        }
        self.state[0] = self.state[0].wrapping_add(a);
        self.state[1] = self.state[1].wrapping_add(b);
        self.state[2] = self.state[2].wrapping_add(c);
        self.state[3] = self.state[3].wrapping_add(d);
        self.state[4] = self.state[4].wrapping_add(e);
        self.state[5] = self.state[5].wrapping_add(f);
        self.state[6] = self.state[6].wrapping_add(g);
        self.state[7] = self.state[7].wrapping_add(h);
    }

    fn update(&mut self, data: &[u8]) {
        self.bitlen = self.bitlen.wrapping_add((data.len() as u64) * 8);
        let mut offset = 0;
        if self.buflen > 0 {
            let take = (64 - self.buflen).min(data.len());
            self.buffer[self.buflen..self.buflen + take].copy_from_slice(&data[..take]);
            self.buflen += take;
            offset += take;
            if self.buflen == 64 {
                let blk = self.buffer;
                self.compress(&blk);
                self.buflen = 0;
            }
        }
        while offset + 64 <= data.len() {
            let blk: [u8; 64] = data[offset..offset + 64].try_into().unwrap();
            self.compress(&blk);
            offset += 64;
        }
        if offset < data.len() {
            let rem = data.len() - offset;
            self.buffer[..rem].copy_from_slice(&data[offset..]);
            self.buflen = rem;
        }
    }

    fn finalize_hex(mut self) -> String {
        self.buffer[self.buflen] = 0x80;
        self.buflen += 1;
        if self.buflen > 56 {
            for b in &mut self.buffer[self.buflen..64] {
                *b = 0;
            }
            let blk = self.buffer;
            self.compress(&blk);
            self.buflen = 0;
        }
        for b in &mut self.buffer[self.buflen..56] {
            *b = 0;
        }
        self.buffer[56..64].copy_from_slice(&self.bitlen.to_be_bytes());
        let blk = self.buffer;
        self.compress(&blk);

        let mut out = String::with_capacity(64);
        for word in &self.state {
            out.push_str(&format!("{:08x}", word));
        }
        out
    }
}

fn sha256_file(path: &Path) -> io::Result<(String, u64)> {
    let mut f = File::open(path)?;
    let mut hasher = Sha256::new();
    let mut buf = vec![0u8; 256 * 1024];
    let mut total: u64 = 0;
    loop {
        let n = f.read(&mut buf)?;
        if n == 0 {
            break;
        }
        hasher.update(&buf[..n]);
        total += n as u64;
    }
    Ok((hasher.finalize_hex(), total))
}

fn json_escape(s: &str) -> String {
    let mut out = String::with_capacity(s.len() + 4);
    for ch in s.chars() {
        match ch {
            '"' => out.push_str("\\\""),
            '\\' => out.push_str("\\\\"),
            '\n' => out.push_str("\\n"),
            '\r' => out.push_str("\\r"),
            '\t' => out.push_str("\\t"),
            c if (c as u32) < 0x20 => out.push_str(&format!("\\u{:04x}", c as u32)),
            c => out.push(c),
        }
    }
    out
}

fn worker_count(item_count: usize) -> usize {
    let cpus = thread::available_parallelism().map(|n| n.get()).unwrap_or(4);
    cpus.clamp(1, 8).min(item_count.max(1))
}

fn run_parallel<T, R, F>(items: Vec<T>, func: F) -> Vec<R>
where
    T: Send + 'static,
    R: Send + 'static,
    F: Fn(T) -> R + Send + Sync + 'static,
{
    let n = items.len();
    if n == 0 {
        return Vec::new();
    }
    let workers = worker_count(n);
    let queue = Arc::new(Mutex::new(items));
    let results = Arc::new(Mutex::new(Vec::with_capacity(n)));
    let f = Arc::new(func);

    let mut handles = Vec::with_capacity(workers);
    for _ in 0..workers {
        let q = Arc::clone(&queue);
        let res = Arc::clone(&results);
        let f_cl = Arc::clone(&f);
        handles.push(thread::spawn(move || loop {
            let item = {
                let mut guard = q.lock().unwrap();
                guard.pop()
            };
            match item {
                Some(v) => {
                    let r = f_cl(v);
                    res.lock().unwrap().push(r);
                }
                None => break,
            }
        }));
    }
    for h in handles {
        let _ = h.join();
    }
    Arc::try_unwrap(results).ok().unwrap().into_inner().unwrap()
}

fn walk_dir(dir: &Path, out: &mut Vec<PathBuf>) {
    if let Ok(entries) = fs::read_dir(dir) {
        for entry in entries.flatten() {
            let p = entry.path();
            if p.is_dir() {
                walk_dir(&p, out);
            } else if p.is_file() {
                out.push(p);
            }
        }
    }
}

fn cmd_hash_files(args: &[String]) {
    let t0 = Instant::now();
    let mut paths: Vec<String> = Vec::new();
    if args.iter().any(|a| a == "--stdin") {
        let stdin = io::stdin();
        for line in stdin.lock().lines().flatten() {
            let trimmed = line.trim();
            if !trimmed.is_empty() {
                paths.push(trimmed.to_string());
            }
        }
    } else {
        paths.extend(args.iter().cloned());
    }

    let items = run_parallel(paths, |p_str| {
        let p = Path::new(&p_str);
        match sha256_file(p) {
            Ok((hash, size)) => (p_str, Some(hash), size, None),
            Err(e) => (p_str, None, 0, Some(e.to_string())),
        }
    });

    let mut files_json = Vec::with_capacity(items.len());
    for (p, hash, size, err) in items {
        match (hash, err) {
            (Some(h), None) => files_json.push(format!(
                "{{\"path\":\"{}\",\"sha256\":\"{}\",\"size_bytes\":{}}}",
                json_escape(&p),
                h,
                size
            )),
            (_, Some(e)) => files_json.push(format!(
                "{{\"path\":\"{}\",\"error\":\"{}\"}}",
                json_escape(&p),
                json_escape(&e)
            )),
            _ => {}
        }
    }
    let elapsed_ms = t0.elapsed().as_secs_f64() * 1000.0;
    println!(
        "{{\"ok\":true,\"accelerator\":\"rust_native\",\"elapsed_ms\":{:.2},\"files\":[{}]}}",
        elapsed_ms,
        files_json.join(",")
    );
}

fn cmd_scan(args: &[String]) {
    let t0 = Instant::now();
    let target = match args.first() {
        Some(p) => PathBuf::from(p),
        None => {
            println!("{{\"ok\":false,\"error\":\"missing directory path\"}}");
            std::process::exit(1);
        }
    };
    let mut paths = Vec::new();
    if target.exists() && target.is_dir() {
        walk_dir(&target, &mut paths);
    }

    let hashed = run_parallel(paths, |p| {
        let ext = p
            .extension()
            .and_then(|s| s.to_str())
            .unwrap_or("")
            .to_lowercase();
        let p_str = p.to_string_lossy().to_string();
        match sha256_file(&p) {
            Ok((hash, size)) => Some((p_str, ext, hash, size)),
            Err(_) => None,
        }
    });

    let mut total_bytes: u64 = 0;
    let mut by_ext: HashMap<String, (u64, u64)> = HashMap::new();
    let mut by_hash: HashMap<String, Vec<(String, u64)>> = HashMap::new();
    let mut file_count: u64 = 0;

    for entry in hashed.into_iter().flatten() {
        let (p_str, ext, hash, size) = entry;
        file_count += 1;
        total_bytes += size;
        let slot = by_ext.entry(ext).or_insert((0, 0));
        slot.0 += 1;
        slot.1 += size;
        by_hash.entry(hash).or_default().push((p_str, size));
    }

    let mut dup_groups = Vec::new();
    let mut reclaimable_bytes: u64 = 0;
    for (hash, list) in by_hash {
        if list.len() > 1 {
            let sz = list[0].1;
            reclaimable_bytes += sz * ((list.len() - 1) as u64);
            let plist: Vec<String> = list
                .iter()
                .map(|(p, _)| format!("\"{}\"", json_escape(p)))
                .collect();
            dup_groups.push(format!(
                "{{\"sha256\":\"{}\",\"size_bytes\":{},\"paths\":[{}]}}",
                hash,
                sz,
                plist.join(",")
            ));
        }
    }

    let ext_json: Vec<String> = by_ext
        .into_iter()
        .map(|(ext, (cnt, sz))| {
            format!(
                "\"{}\":{{\"count\":{},\"bytes\":{}}}",
                json_escape(&ext),
                cnt,
                sz
            )
        })
        .collect();

    let elapsed_ms = t0.elapsed().as_secs_f64() * 1000.0;
    println!(
        "{{\"ok\":true,\"accelerator\":\"rust_native\",\"elapsed_ms\":{:.2},\"file_count\":{},\"total_bytes\":{},\"duplicate_reclaimable_bytes\":{},\"by_ext\":{{{}}},\"duplicates\":[{}]}}",
        elapsed_ms,
        file_count,
        total_bytes,
        reclaimable_bytes,
        ext_json.join(","),
        dup_groups.join(",")
    );
}

fn cmd_verify() {
    let t0 = Instant::now();
    let mut pairs: Vec<(String, String)> = Vec::new();
    let stdin = io::stdin();
    for line in stdin.lock().lines().flatten() {
        let trimmed = line.trim();
        if let Some((expected, path)) = trimmed.split_once('\t') {
            let e = expected.trim().to_lowercase();
            let p = path.trim();
            if !e.is_empty() && !p.is_empty() {
                pairs.push((e, p.to_string()));
            }
        }
    }

    let results = run_parallel(pairs, |(expected, p_str)| {
        let p = Path::new(&p_str);
        if !p.exists() {
            return (p_str, "missing", String::new(), expected);
        }
        match sha256_file(p) {
            Ok((actual, _)) if actual == expected => (p_str, "ok", actual, expected),
            Ok((actual, _)) => (p_str, "corrupted", actual, expected),
            Err(_) => (p_str, "missing", String::new(), expected),
        }
    });

    let mut ok_count: u64 = 0;
    let mut missing: Vec<String> = Vec::new();
    let mut corrupted: Vec<String> = Vec::new();
    for (p, status, actual, expected) in &results {
        match *status {
            "ok" => ok_count += 1,
            "missing" => missing.push(format!("\"{}\"", json_escape(p))),
            "corrupted" => corrupted.push(format!(
                "{{\"path\":\"{}\",\"expected\":\"{}\",\"actual\":\"{}\"}}",
                json_escape(p),
                expected,
                actual
            )),
            _ => {}
        }
    }
    let elapsed_ms = t0.elapsed().as_secs_f64() * 1000.0;
    println!(
        "{{\"ok\":true,\"accelerator\":\"rust_native\",\"elapsed_ms\":{:.2},\"checked\":{},\"valid\":{},\"missing\":[{}],\"corrupted\":[{}]}}",
        elapsed_ms,
        results.len(),
        ok_count,
        missing.join(","),
        corrupted.join(",")
    );
}

fn main() {
    let args: Vec<String> = env::args().collect();
    if args.len() < 2 {
        eprintln!("usage: lexia-vault <hash-files|scan|verify> [...]");
        std::process::exit(2);
    }
    match args[1].as_str() {
        "hash-files" => cmd_hash_files(&args[2..]),
        "scan" => cmd_scan(&args[2..]),
        "verify" => cmd_verify(),
        other => {
            eprintln!("unknown subcommand: {}", other);
            std::process::exit(2);
        }
    }
}
