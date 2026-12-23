package dev.hoghm.idea;

import com.intellij.openapi.project.DumbAware;
import com.intellij.openapi.project.Project;
import com.intellij.openapi.wm.ToolWindow;
import com.intellij.openapi.wm.ToolWindowFactory;
import com.intellij.ui.content.Content;
import com.intellij.ui.content.ContentFactory;

public final class HoghmToolWindowFactory implements ToolWindowFactory, DumbAware {
    @Override public void createToolWindowContent(Project project,ToolWindow toolWindow) {
        HoghmPanel panel=new HoghmPanel(project);
        Content content=ContentFactory.getInstance().createContent(panel,"",false); content.setDisposer(panel); toolWindow.getContentManager().addContent(content);
    }
}
