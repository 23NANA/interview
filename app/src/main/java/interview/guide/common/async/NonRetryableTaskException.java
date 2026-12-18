package interview.guide.common.async;

import interview.guide.common.exception.BusinessException;
import interview.guide.common.exception.ErrorCode;

/** 当前业务步骤已经处理完重试，消费者只记录终态，不重新投递整条任务。 */
public final class NonRetryableTaskException extends BusinessException {
  public NonRetryableTaskException(ErrorCode code, String message, Throwable cause) {
    super(code, message, cause);
  }
}
