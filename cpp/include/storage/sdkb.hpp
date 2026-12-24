#pragma once

#include <array>
#include <cstddef>
#include <cstdint>
#include <filesystem>
#include <span>
#include <stdexcept>
#include <string>
#include <string_view>
#include <utility>
#include <vector>

#include "core/tables.hpp"

namespace sudoku {

inline constexpr std::size_t kSdkbHeaderSize = 32;
inline constexpr std::size_t kSdkbRecordSize = 60;
inline constexpr std::size_t kSdkbPayloadOffset = 51;
inline constexpr std::size_t kSdkbPayloadSize = 9;
inline constexpr uint16_t kSdkbVersion = 1;

/// 9-byte scorer-owned payload at record bytes [51..59].
struct Payload {
    uint8_t difficulty_tier = 0;
    uint16_t max_step_score = 0;
    uint16_t decayed_sum = 0;
    uint32_t technique_mask = 0;

    constexpr bool operator==(const Payload&) const noexcept = default;
};

struct SdkbHeader {
    uint16_t version = 0;
    uint8_t dedup_mode = 0;
    uint8_t flags = 0;
    uint64_t record_count = 0;
    std::array<uint8_t, kSdkbHeaderSize> raw{};
};

struct PuzzleRecord {
    uint64_t index = 0;
    std::array<uint8_t, kCells> cells{};
    uint64_t minlex_hash = 0;
    uint8_t clues = 0;
    uint8_t is_minimal = 0;
    Payload payload{};
    std::array<uint8_t, kSdkbRecordSize> raw{};
};

class SdkbFormatError : public std::runtime_error {
public:
    using std::runtime_error::runtime_error;
};

/// Unpack 41 nibble-packed bytes into 81 digits in 0..9. Throws SdkbFormatError on invariant violation.
std::array<uint8_t, kCells> unpack_grid81(std::span<const uint8_t, 41> packed);

/// Pack 81 digits in 0..9 into 41 nibble-packed bytes. Throws SdkbFormatError on out-of-range digit.
std::array<uint8_t, 41> pack_grid81(std::span<const uint8_t, kCells> cells);

/// Read and validate the 32-byte .sdkb v1 header against file size.
SdkbHeader read_header(const std::filesystem::path& path);

/// Read all validated PuzzleRecord entries from a .sdkb v1 shard in a single buffered read.
std::vector<PuzzleRecord> read_records(const std::filesystem::path& path);

/// Run the full SDKB_FORMAT.md §6.2 integrity checklist. Returns empty vector iff valid.
std::vector<std::string> validate_file(const std::filesystem::path& path);

/// Atomically copy `in_path` to `out_path`, preserving header [0..31] and record bytes [0..50]
/// verbatim and updating ONLY scorer-owned bytes [51..59] for records in `payloads`.
/// `payloads` must have size equal to record_count. Returns number of records written.
uint64_t write_copy_out_atomic(
    const std::filesystem::path& in_path,
    const std::filesystem::path& out_path,
    std::span<const Payload> payloads);

/// Write 9-byte payloads directly into bytes [51..59] of specified record indices in-place.
void write_payloads_inplace(
    const std::filesystem::path& path,
    std::span<const std::pair<uint64_t, Payload>> updates);

/// Parse an 81-cell Sudoku string ('.', '0', '-' = empty; whitespace ignored).
std::array<uint8_t, kCells> parse_grid_str(std::string_view text);

/// Load 81-char puzzles from a text file (skips blank lines and '#' comments).
std::vector<std::array<uint8_t, kCells>> load_txt(const std::filesystem::path& path);

}  // namespace sudoku
