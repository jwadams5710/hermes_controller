import Foundation
import Darwin

/// One UI owner per control home, independent of bundle path or app copy.
final class ControllerInstanceLock {
    private var fd: Int32 = -1
    func acquire(home: URL) throws -> Bool {
        try FileManager.default.createDirectory(at: home, withIntermediateDirectories: true)
        fd = Darwin.open(home.appendingPathComponent("controller-ui.lock").path, O_CREAT | O_RDWR | O_CLOEXEC, 0o600)
        guard fd >= 0 else { throw NSError(domain: NSPOSIXErrorDomain, code: Int(errno)) }
        if flock(fd, LOCK_EX | LOCK_NB) == 0 { return true }
        let code = errno
        close(fd); fd = -1
        if code == EWOULDBLOCK || code == EAGAIN { return false }
        throw NSError(domain: NSPOSIXErrorDomain, code: Int(code))
    }
    deinit { if fd >= 0 { close(fd) } }
}
