# AgentOrb Indexer — Worker Cloudflare (data on-chain 24 jam)

Worker ini menggantikan refresh manual: setiap 5 menit dia memindai
blockchain BNB, membangun ulang `orbs.json` + `status.json`, dan
menyimpannya ke repo ini secara otomatis. Tidak ada lagi data basi dan
tidak ada lagi kartu persetujuan push.

Kode: `worker.js` di folder ini. Sekali setup (±10 menit, semua dari
browser HP), setelah itu jalan sendiri selamanya. Paket gratis
Cloudflare cukup.

## Langkah 1 — Akun Cloudflare

1. Buka https://dash.cloudflare.com/sign-up — daftar gratis (email + password).
2. Masuk ke dashboard.

## Langkah 2 — Buat tempat penyimpanan state (KV)

1. Di menu kiri: **Storage & Databases → KV**.
2. **Create namespace**, nama: `agentorb-state`, Create.

## Langkah 3 — Buat Worker dan tempel kode

1. Menu kiri: **Workers & Pages → Create → Create Worker**.
2. Nama: `agentorb-indexer` → **Deploy** (dia akan membuat contoh dulu, abaikan).
3. Klik **Edit code**.
4. Hapus semua isi editor, lalu tempel isi file ini:
   https://raw.githubusercontent.com/talvio-io/Agent-Orb/main/worker/worker.js
   (buka link itu, salin semua teksnya).
5. **Deploy** (tombol kanan atas).

## Langkah 4 — Sambungkan KV ke Worker

1. Buka Worker `agentorb-indexer` → **Settings → Bindings → Add**.
2. Pilih **KV namespace**: Variable name = `STATE` (huruf besar, persis),
   Namespace = `agentorb-state` → **Deploy**.

## Langkah 5 — Jadwal otomatis tiap 5 menit

1. Worker → **Settings → Triggers** (di sebagian tampilan: **Triggers & Jobs**).
2. **Cron Triggers → Add**: isi `*/5 * * * *` → Add.

## Langkah 6 — Token GitHub (izin menulis 2 file data saja)

1. Buka https://github.com/settings/personal-access-tokens/new
   (login sebagai **talvio-io**).
2. Token name: `agentorb-indexer`. Expiration: 1 tahun.
3. **Repository access: Only select repositories → Agent-Orb**.
4. **Permissions → Repository permissions → Contents: Read and write**.
5. **Generate token** → salin tokennya (hanya tampil sekali).

## Langkah 7 — Simpan token sebagai rahasia Worker

1. Worker → **Settings → Variables and Secrets → Add**:
   - Type **Secret**, name `GH_TOKEN`, value = token GitHub tadi.
   - Type **Secret**, name `SYNC_KEY`, value = kata acak bebas (mis. `orb-` + kata pilihanmu).
2. **Deploy**.

## Langkah 8 — Tes

1. Tunggu maksimal 5 menit (jadwal cron), atau picu langsung dari
   **Settings → Triggers → Cron Triggers → Run**.
2. Buka alamat Worker-mu (bentuknya
   `https://agentorb-indexer.<akun>.workers.dev`) — harus tampil ringkasan
   run terakhir (minted, claimed, toBlock), bukan error.
3. Cek https://agentorb.live/status.json — `updatedAt` harus baru.
4. Kirim alamat Worker itu ke Muse untuk verifikasi akhir.

## Catatan

- Watchdog lama (punya Muse) tetap jalan sebagai cadangan sampai Worker
  ini terbukti stabil beberapa hari; setelah itu watchdog dimatikan.
- Token GitHub kedaluwarsa setelah 1 tahun — buat ulang (Langkah 6–7)
  saat itu tiba.
- Worker tidak memegang kunci wallet apa pun dan tidak bisa memindahkan
  dana. Izinnya hanya menulis `orbs.json` dan `status.json` di repo ini.
