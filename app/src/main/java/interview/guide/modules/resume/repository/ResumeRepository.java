package interview.guide.modules.resume.repository;

import interview.guide.modules.resume.model.ResumeEntity;
import org.springframework.data.jpa.repository.JpaRepository;
import org.springframework.data.jpa.repository.Lock;
import jakarta.persistence.LockModeType;
import org.springframework.stereotype.Repository;

import java.util.Optional;
import java.util.List;

/**
 * 简历Repository
 */
@Repository
public interface ResumeRepository extends JpaRepository<ResumeEntity, Long> {
    @Lock(LockModeType.PESSIMISTIC_WRITE)
    Optional<ResumeEntity> findLockedById(Long id);
    
    /**
     * 根据文件哈希查找简历（用于去重）
     */
    Optional<ResumeEntity> findByFileHash(String fileHash);

    Optional<ResumeEntity> findByOwnerIdAndFileHash(Long ownerId, String fileHash);

    Optional<ResumeEntity> findByIdAndOwnerId(Long id, Long ownerId);

    List<ResumeEntity> findAllByOwnerIdOrderByUploadedAtDesc(Long ownerId);
    
    /**
     * 检查文件哈希是否存在
     */
    boolean existsByFileHash(String fileHash);

    boolean existsByOwnerIdAndFileHash(Long ownerId, String fileHash);
}
