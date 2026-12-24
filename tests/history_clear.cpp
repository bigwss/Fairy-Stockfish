// Linux regression test for Thread::clear(). Link in place of main.cpp with
// -Wl,--wrap=madvise. See docs/benchmarks/history/rv1126b/README.md.

#include <cerrno>
#include <cstdlib>
#include <cstring>
#include <iostream>
#include <memory>
#include <sys/mman.h>
#include <unistd.h>

#include "thread.h"
#include "uci.h"

using namespace Stockfish;

static bool forceFailure;
static int discardCalls;

extern "C" int __real_madvise(void *, size_t, int);

extern "C" int __wrap_madvise(void *address, size_t length, int advice)
{
    if (advice == MADV_DONTNEED) {
        if (uintptr_t(address) % getpagesize() || !length || length % getpagesize())
            std::abort();
        ++discardCalls;
        if (forceFailure) {
            errno = EINVAL;
            return -1;
        }
    }
    return __real_madvise(address, length, advice);
}

int main()
{
    Options["Threads"] << UCI::Option(1, 1, 512);
    auto thread = std::make_unique<Thread>(0);
    auto captures = std::make_unique<CapturePieceToHistory>();
    auto expected = std::make_unique<ContinuationHistory>();

    // Build the reference with the original element-wise reset.
    captures->fill(0);
    for (auto &to : *expected)
        for (auto &history : to)
            history->fill(0);
    (*expected)[NO_PIECE][0]->fill(Search::CounterMovePruneThreshold - 1);

    for (bool fail : { false, true, false, true }) {
        thread->trend = Score(407);  // Immediately follows the history tables
        thread->captureHistory.fill(155);
        for (auto &check : thread->continuationHistory)
            for (auto &table : check)
                for (auto &to : table)
                    for (auto &history : to)
                        history->fill(22);

        forceFailure = fail;
        discardCalls = 0;
        thread->clear();
        if (discardCalls != 2 || thread->trend != Score(407) ||
            std::memcmp(&thread->captureHistory, captures.get(), sizeof(*captures)))
            return EXIT_FAILURE;
        for (auto &check : thread->continuationHistory)
            for (auto &table : check)
                if (std::memcmp(&table, expected.get(), sizeof(*expected)))
                    return EXIT_FAILURE;
    }
    std::cout << "History reset and fallback passed" << std::endl;
}
