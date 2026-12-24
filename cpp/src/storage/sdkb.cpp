#ifdef _WIN32
#ifndef WIN32_LEAN_AND_MEAN
#define WIN32_LEAN_AND_MEAN
#endif
#ifndef NOMINMAX
#define NOMINMAX
#endif
#include <windows.h>
#endif

#include "storage/sdkb.hpp"

#include <cstring>
#include <fstream>
#include <sstream>
#include <unordered_set>

namespace sudoku {
namespace {

uint16_t read_u16_le(const uint8_t* p) noexcept {
    return static_cast<uint16_t>(p[0]) | (static_cast<uint16_t>(p[1]) << 8);
}

uint32_t read_u32_le(const uint8_t* p) noexcept {
    return static_cast<uint32_t>(p[0]) |
           (static_cast<uint32_t>(p[1]) << 8) |
           (static_cast<uint32_t>(p[2]) << 16) |
           (static_cast<uint32_t>(p[3]) << 24);
}

uint64_t read_u64_le(const uint8_t* p) noexcept {
    uint64_t v = 0;
    for (int i = 0; i < 8; ++i) {
        v |= static_cast<uint64_t>(p[i]) << (8 * i);
    }
    return v;
}

void write_u16_le(uint8_t* p, uint16_t v) noexcept {
    p[0] = static_cast<uint8_t>(v & 0xFFu);
    p[1] = static_cast<uint8_t>((v >> 8) & 0xFFu);
}

void write_u32_le(uint8_t* p, uint32_t v) noexcept {
    p[0] = static_cast<uint8_t>(v & 0xFFu);
    p[1] = static_cast<uint8_t>((v >> 8) & 0xFFu);
    p[2] = static_cast<uint8_t>((v >> 16) & 0xFFu);
    p[3] = static_cast<uint8_t>((v >> 24) & 0xFFu);
}

void encode_payload(uint8_t* dst9, const Payload& pl) noexcept {
    dst9[0] = pl.difficulty_tier;
    write_u16_le(dst9 + 1, pl.max_step_score);
    write_u16_le(dst9 + 3, pl.decayed_sum);
    write_u32_le(dst9 + 5, pl.technique_mask);
}

Payload decode_payload(const uint8_t* src9) noexcept {
    Payload pl{};
    pl.difficulty_tier = src9[0];
    pl.max_step_score = read_u16_le(src9 + 1);
    pl.decayed_sum = read_u16_le(src9 + 3);
    pl.technique_mask = read_u32_le(src9 + 5);
    return pl;
}

SdkbHeader parse_header_bytes(
    const std::array<uint8_t, kSdkbHeaderSize>& hdr_bytes,
    uint64_t file_size) {
    if (hdr_bytes[0] != 'S' || hdr_bytes[1] != 'D' || hdr_bytes[2] != 'K' || hdr_bytes[3] != 'B') {
        throw SdkbFormatError("Invalid SDKB magic");
    }
    const uint16_t version = read_u16_le(hdr_bytes.data() + 4);
    if (version != kSdkbVersion) {
        throw SdkbFormatError("Unsupported SDKB version: " + std::to_string(version));
    }
    const uint8_t dedup_mode = hdr_bytes[6];
    if (dedup_mode != 0 && dedup_mode != 1) {
        throw SdkbFormatError("Invalid dedup_mode: " + std::to_string(dedup_mode));
    }
    const uint8_t flags = hdr_bytes[7];
    const uint64_t record_count = read_u64_le(hdr_bytes.data() + 8);

    if (file_size < kSdkbHeaderSize || (file_size - kSdkbHeaderSize) % kSdkbRecordSize != 0) {
        throw SdkbFormatError("Corrupt .sdkb file size: " + std::to_string(file_size));
    }
    const uint64_t expected_count = (file_size - kSdkbHeaderSize) / kSdkbRecordSize;
    if (expected_count != record_count) {
        throw SdkbFormatError(
            "Header record_count (" + std::to_string(record_count) +
            ") != file records (" + std::to_string(expected_count) + ")");
    }

    SdkbHeader hdr{};
    hdr.version = version;
    hdr.dedup_mode = dedup_mode;
    hdr.flags = flags;
    hdr.record_count = record_count;
    hdr.raw = hdr_bytes;
    return hdr;
}

void atomic_replace_file(
    const std::filesystem::path& tmp_path,
    const std::filesystem::path& dst_path) {
#ifdef _WIN32
    if (!MoveFileExW(
            tmp_path.c_str(),
            dst_path.c_str(),
            MOVEFILE_REPLACE_EXISTING | MOVEFILE_WRITE_THROUGH)) {
        DWORD err = GetLastError();
        std::error_code ec;
        std::filesystem::remove(tmp_path, ec);
        throw std::runtime_error(
            "MoveFileExW failed with error code " + std::to_string(err));
    }
#else
    std::filesystem::rename(tmp_path, dst_path);
#endif
}

}  // namespace

std::array<uint8_t, kCells> unpack_grid81(std::span<const uint8_t, 41> packed) {
    if ((packed[40] & 0xF0u) != 0) {
        throw SdkbFormatError("packed_puzzle[40] high nibble must be 0");
    }
    std::array<uint8_t, kCells> cells{};
    for (int k = 0; k < 40; ++k) {
        uint8_t b = packed[k];
        uint8_t lo = b & 0x0Fu;
        uint8_t hi = (b >> 4) & 0x0Fu;
        if (lo > 9 || hi > 9) {
            throw SdkbFormatError("Invalid cell value in packed_puzzle byte " + std::to_string(k));
        }
        cells[2 * k] = lo;
        cells[2 * k + 1] = hi;
    }
    uint8_t last = packed[40] & 0x0Fu;
    if (last > 9) {
        throw SdkbFormatError("Invalid cell value at cell 80");
    }
    cells[80] = last;
    return cells;
}

std::array<uint8_t, 41> pack_grid81(std::span<const uint8_t, kCells> cells) {
    std::array<uint8_t, 41> out{};
    for (int k = 0; k < 40; ++k) {
        uint8_t c0 = cells[2 * k];
        uint8_t c1 = cells[2 * k + 1];
        if (c0 > 9 || c1 > 9) {
            throw SdkbFormatError("Cell value out of range 0..9 at pair " + std::to_string(k));
        }
        out[k] = static_cast<uint8_t>((c0 & 0x0Fu) | ((c1 & 0x0Fu) << 4));
    }
    if (cells[80] > 9) {
        throw SdkbFormatError("Cell 80 out of range 0..9");
    }
    out[40] = static_cast<uint8_t>(cells[80] & 0x0Fu);
    return out;
}

SdkbHeader read_header(const std::filesystem::path& path) {
    if (!std::filesystem::is_regular_file(path)) {
        throw SdkbFormatError("File does not exist: " + path.string());
    }
    const uint64_t file_size = std::filesystem::file_size(path);
    if (file_size < kSdkbHeaderSize) {
        throw SdkbFormatError("File smaller than 32-byte header: " + std::to_string(file_size));
    }
    std::ifstream fin(path, std::ios::binary);
    if (!fin) {
        throw SdkbFormatError("Failed to open .sdkb file: " + path.string());
    }
    std::array<uint8_t, kSdkbHeaderSize> hdr_bytes{};
    fin.read(reinterpret_cast<char*>(hdr_bytes.data()), kSdkbHeaderSize);
    if (fin.gcount() != static_cast<std::streamsize>(kSdkbHeaderSize)) {
        throw SdkbFormatError("Truncated SDKB header");
    }
    return parse_header_bytes(hdr_bytes, file_size);
}

std::vector<PuzzleRecord> read_records(const std::filesystem::path& path) {
    if (!std::filesystem::is_regular_file(path)) {
        throw SdkbFormatError("File does not exist: " + path.string());
    }
    const uint64_t file_size = std::filesystem::file_size(path);
    if (file_size < kSdkbHeaderSize) {
        throw SdkbFormatError("File smaller than 32-byte header: " + std::to_string(file_size));
    }

    std::ifstream fin(path, std::ios::binary);
    if (!fin) {
        throw SdkbFormatError("Failed to open .sdkb file: " + path.string());
    }

    std::vector<uint8_t> buf(static_cast<std::size_t>(file_size));
    fin.read(reinterpret_cast<char*>(buf.data()), static_cast<std::streamsize>(file_size));
    if (static_cast<uint64_t>(fin.gcount()) != file_size) {
        throw SdkbFormatError("Failed to read complete .sdkb file");
    }

    std::array<uint8_t, kSdkbHeaderSize> hdr_bytes{};
    std::memcpy(hdr_bytes.data(), buf.data(), kSdkbHeaderSize);
    const SdkbHeader hdr = parse_header_bytes(hdr_bytes, file_size);

    std::vector<PuzzleRecord> records;
    records.reserve(static_cast<std::size_t>(hdr.record_count));

    for (uint64_t idx = 0; idx < hdr.record_count; ++idx) {
        const uint8_t* raw_ptr = buf.data() + kSdkbHeaderSize + idx * kSdkbRecordSize;
        PuzzleRecord rec{};
        rec.index = idx;
        std::memcpy(rec.raw.data(), raw_ptr, kSdkbRecordSize);
        rec.cells = unpack_grid81(std::span<const uint8_t, 41>(raw_ptr, 41));
        rec.minlex_hash = read_u64_le(raw_ptr + 41);
        rec.clues = raw_ptr[49];
        rec.is_minimal = raw_ptr[50];
        rec.payload = decode_payload(raw_ptr + kSdkbPayloadOffset);
        records.push_back(rec);
    }
    return records;
}

std::vector<std::string> validate_file(const std::filesystem::path& path) {
    std::vector<std::string> errors;
    if (!std::filesystem::is_regular_file(path)) {
        errors.push_back("File does not exist: " + path.string());
        return errors;
    }

    const uint64_t file_size = std::filesystem::file_size(path);
    if (file_size < kSdkbHeaderSize) {
        errors.push_back("file_size (" + std::to_string(file_size) + ") < 32");
        return errors;
    }

    std::ifstream fin(path, std::ios::binary);
    if (!fin) {
        errors.push_back("Failed to open file: " + path.string());
        return errors;
    }

    std::vector<uint8_t> buf(static_cast<std::size_t>(file_size));
    fin.read(reinterpret_cast<char*>(buf.data()), static_cast<std::streamsize>(file_size));
    if (static_cast<uint64_t>(fin.gcount()) != file_size) {
        errors.push_back("Failed to read complete file");
        return errors;
    }

    std::array<uint8_t, kSdkbHeaderSize> hdr_bytes{};
    std::memcpy(hdr_bytes.data(), buf.data(), kSdkbHeaderSize);
    SdkbHeader hdr{};
    try {
        hdr = parse_header_bytes(hdr_bytes, file_size);
    } catch (const SdkbFormatError& exc) {
        errors.push_back(exc.what());
        return errors;
    }

    std::unordered_set<uint64_t> seen_hashes;
    seen_hashes.reserve(static_cast<std::size_t>(hdr.record_count));

    for (uint64_t idx = 0; idx < hdr.record_count; ++idx) {
        const uint8_t* raw_ptr = buf.data() + kSdkbHeaderSize + idx * kSdkbRecordSize;
        if ((raw_ptr[40] & 0xF0u) != 0) {
            errors.push_back("Record " + std::to_string(idx) + ": packed_puzzle[40] high nibble non-zero");
            continue;
        }
        std::array<uint8_t, kCells> cells{};
        try {
            cells = unpack_grid81(std::span<const uint8_t, 41>(raw_ptr, 41));
        } catch (const SdkbFormatError& exc) {
            errors.push_back("Record " + std::to_string(idx) + ": " + exc.what());
            continue;
        }
        uint8_t actual_clues = 0;
        for (uint8_t v : cells) {
            if (v != 0) ++actual_clues;
        }
        const uint8_t clues = raw_ptr[49];
        const uint8_t is_minimal = raw_ptr[50];
        const uint64_t minlex_hash = read_u64_le(raw_ptr + 41);

        if (actual_clues != clues) {
            errors.push_back(
                "Record " + std::to_string(idx) + ": clues field (" + std::to_string(clues) +
                ") != actual (" + std::to_string(actual_clues) + ")");
        }
        if (is_minimal != 0 && is_minimal != 1) {
            errors.push_back(
                "Record " + std::to_string(idx) + ": invalid is_minimal (" +
                std::to_string(is_minimal) + ")");
        }
        if (!seen_hashes.insert(minlex_hash).second) {
            errors.push_back("Record " + std::to_string(idx) + ": duplicate minlex_hash");
        }
    }

    return errors;
}

uint64_t write_copy_out_atomic(
    const std::filesystem::path& in_path,
    const std::filesystem::path& out_path,
    std::span<const Payload> payloads) {
    const uint64_t file_size = std::filesystem::file_size(in_path);
    std::ifstream fin(in_path, std::ios::binary);
    if (!fin) {
        throw SdkbFormatError("Failed to open input .sdkb: " + in_path.string());
    }

    std::vector<uint8_t> buf(static_cast<std::size_t>(file_size));
    fin.read(reinterpret_cast<char*>(buf.data()), static_cast<std::streamsize>(file_size));
    if (static_cast<uint64_t>(fin.gcount()) != file_size) {
        throw SdkbFormatError("Failed to read complete input .sdkb");
    }
    fin.close();

    std::array<uint8_t, kSdkbHeaderSize> hdr_bytes{};
    std::memcpy(hdr_bytes.data(), buf.data(), kSdkbHeaderSize);
    const SdkbHeader hdr = parse_header_bytes(hdr_bytes, file_size);

    if (payloads.size() != hdr.record_count) {
        throw std::invalid_argument(
            "payloads size (" + std::to_string(payloads.size()) +
            ") != record_count (" + std::to_string(hdr.record_count) + ")");
    }

    for (uint64_t idx = 0; idx < hdr.record_count; ++idx) {
        uint8_t* dst = buf.data() + kSdkbHeaderSize + idx * kSdkbRecordSize + kSdkbPayloadOffset;
        encode_payload(dst, payloads[static_cast<std::size_t>(idx)]);
    }

    if (out_path.has_parent_path()) {
        std::filesystem::create_directories(out_path.parent_path());
    }
    std::filesystem::path tmp_path = out_path;
    tmp_path += ".tmp";

    {
        std::ofstream fout(tmp_path, std::ios::binary | std::ios::trunc);
        if (!fout) {
            throw std::runtime_error("Failed to open temp output .sdkb: " + tmp_path.string());
        }
        fout.write(reinterpret_cast<const char*>(buf.data()), static_cast<std::streamsize>(buf.size()));
        if (!fout) {
            throw std::runtime_error("Failed to write temp output .sdkb: " + tmp_path.string());
        }
    }

    atomic_replace_file(tmp_path, out_path);
    return hdr.record_count;
}

void write_payloads_inplace(
    const std::filesystem::path& path,
    std::span<const std::pair<uint64_t, Payload>> updates) {
    const SdkbHeader hdr = read_header(path);
    for (const auto& [idx, _] : updates) {
        if (idx >= hdr.record_count) {
            throw std::out_of_range("Record index out of range: " + std::to_string(idx));
        }
    }

    std::fstream fio(path, std::ios::binary | std::ios::in | std::ios::out);
    if (!fio) {
        throw std::runtime_error("Failed to open .sdkb for in-place update: " + path.string());
    }

    uint8_t enc[kSdkbPayloadSize];
    for (const auto& [idx, pl] : updates) {
        const std::streamoff offset = static_cast<std::streamoff>(
            kSdkbHeaderSize + idx * kSdkbRecordSize + kSdkbPayloadOffset);
        encode_payload(enc, pl);
        fio.seekp(offset);
        fio.write(reinterpret_cast<const char*>(enc), kSdkbPayloadSize);
        if (!fio) {
            throw std::runtime_error("In-place payload write failed at record " + std::to_string(idx));
        }
    }
}

std::array<uint8_t, kCells> parse_grid_str(std::string_view text) {
    std::array<uint8_t, kCells> cells{};
    int n = 0;
    for (char ch : text) {
        if (ch == ' ' || ch == '\t' || ch == '\r' || ch == '\n') continue;
        if (n >= kCells) {
            throw std::invalid_argument("Expected 81 cells in grid string, got more");
        }
        if (ch >= '1' && ch <= '9') {
            cells[n++] = static_cast<uint8_t>(ch - '0');
        } else if (ch == '.' || ch == '0' || ch == '-') {
            cells[n++] = 0;
        } else {
            throw std::invalid_argument(std::string("Unexpected character in grid string: ") + ch);
        }
    }
    if (n != kCells) {
        throw std::invalid_argument(
            "Expected 81 cells in grid string, got " + std::to_string(n));
    }
    return cells;
}

std::vector<std::array<uint8_t, kCells>> load_txt(const std::filesystem::path& path) {
    std::ifstream fin(path);
    if (!fin) {
        throw std::runtime_error("Failed to open .txt file: " + path.string());
    }
    std::vector<std::array<uint8_t, kCells>> puzzles;
    std::string line;
    int line_no = 0;
    while (std::getline(fin, line)) {
        ++line_no;
        std::size_t first = line.find_first_not_of(" \t\r\n");
        if (first == std::string::npos || line[first] == '#') continue;
        try {
            puzzles.push_back(parse_grid_str(line));
        } catch (const std::exception& exc) {
            throw std::invalid_argument(
                path.string() + ":" + std::to_string(line_no) + ": " + exc.what());
        }
    }
    return puzzles;
}

}  // namespace sudoku
