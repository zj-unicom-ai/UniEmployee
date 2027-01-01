<!-- 资源中心：技能/工具/知识库/SOP/连接器 的查看与 CRUD，普通用户只读 -->
<template>
  <div class="res-page">
    <!-- 页头 -->
    <header class="res-head">
      <h1 class="res-head-title">资源中心</h1>
      <p class="res-head-sub">统一管理数字员工可复用的能力资产：技能规程、原子工具、知识库、SOP 流程与外部连接器。</p>
    </header>

    <!-- 分类切换：图标 + 数量 -->
    <nav class="res-tiles">
      <button
        v-for="t in tabs"
        :key="t.key"
        type="button"
        class="res-tile"
        :class="{ active: activeTab === t.key }"
        @click="switchTab(t.key)"
      >
        <span class="tile-icon" :style="{ color: t.color, background: t.soft }">
          <svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.6" stroke-linecap="round" stroke-linejoin="round" v-html="t.icon"></svg>
        </span>
        <span class="tile-body">
          <span class="tile-count">{{ t.count }}</span>
          <span class="tile-label">{{ t.label }}</span>
        </span>
      </button>
    </nav>

    <!-- 技能 -->
    <section v-if="activeTab === 'skills'" class="res-section">
      <div class="res-toolbar">
        <n-input v-model:value="keyword" clearable size="small" placeholder="搜索名称、ID 或描述" class="res-search" />
        <span class="res-hint">技能规程以 SKILL.md 沉淀，员工运行时按需读取</span>
        <span class="res-spacer"></span>
        <n-button v-if="isAdmin" size="small" type="primary" @click="openModal('skills')">+ 新建技能</n-button>
      </div>
      <div v-if="skillList.length" class="card-grid">
        <article v-for="it in skillList" :key="it.id" class="res-card">
          <div class="card-top">
            <span class="card-icon" :style="{ color: '#2563eb', background: '#eff6ff' }">
              <svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.6" stroke-linecap="round" stroke-linejoin="round" v-html="ICON_PATHS.skills"></svg>
            </span>
            <div class="card-title">
              <div class="card-name">{{ it.name }}</div>
              <code class="card-id">{{ it.id }}</code>
            </div>
            <n-tag v-if="!it.is_custom" size="tiny" round :bordered="false">内置</n-tag>
            <n-tag v-else type="info" size="tiny" round :bordered="false">自定义</n-tag>
          </div>
          <p class="card-desc">{{ it.description || '暂无描述' }}</p>
          <div v-if="isAdmin" class="card-acts">
            <n-button size="tiny" quaternary @click="viewSkillContent(it)">查看内容</n-button>
            <n-button size="tiny" quaternary type="error" @click="delItem('skills', it.id)">删除</n-button>
          </div>
        </article>
      </div>
      <n-empty v-else :description="keyword ? '没有匹配的技能' : '还没有技能'" class="res-empty" />
    </section>

    <!-- 工具 -->
    <section v-if="activeTab === 'tools'" class="res-section">
      <div class="res-toolbar">
        <n-input v-model:value="keyword" clearable size="small" placeholder="搜索名称、ID 或描述" class="res-search" />
        <span class="res-hint">工具由代码注册，此处仅维护元信息与审批策略</span>
      </div>
      <div v-if="toolList.length" class="card-grid">
        <article v-for="it in toolList" :key="it.id" class="res-card">
          <div class="card-top">
            <span class="card-icon" :style="{ color: '#7c3aed', background: '#f5f3ff' }">
              <svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.6" stroke-linecap="round" stroke-linejoin="round" v-html="ICON_PATHS.tools"></svg>
            </span>
            <div class="card-title">
              <div class="card-name">{{ it.name }}</div>
              <code class="card-id">{{ it.id }}</code>
            </div>
            <n-tag v-if="it.is_global" type="info" size="tiny" round :bordered="false">内置</n-tag>
            <n-tag v-if="it.needs_approval" type="warning" size="tiny" round :bordered="false">需审批</n-tag>
          </div>
          <p class="card-desc">{{ it.description || '暂无描述' }}</p>
          <div v-if="isAdmin" class="card-acts">
            <n-button size="tiny" quaternary @click="openModal('tools', it)">编辑</n-button>
          </div>
        </article>
      </div>
      <n-empty v-else :description="keyword ? '没有匹配的工具' : '还没有工具'" class="res-empty" />
    </section>

    <!-- 知识库 -->
    <section v-if="activeTab === 'kbs'" class="res-section">
      <div class="res-toolbar">
        <n-input v-model:value="keyword" clearable size="small" placeholder="搜索名称、ID 或描述" class="res-search" />
        <span class="res-hint">知识库按员工绑定，回答时标注来源</span>
        <span class="res-spacer"></span>
        <n-button v-if="isAdmin" size="small" type="primary" @click="openModal('kbs')">+ 新建知识库</n-button>
      </div>
      <div v-if="kbList.length" class="card-grid">
        <article v-for="kb in kbList" :key="kb.id" class="res-card">
          <div class="card-top">
            <span class="card-icon" :style="{ color: '#059669', background: '#ecfdf5' }">
              <svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.6" stroke-linecap="round" stroke-linejoin="round" v-html="ICON_PATHS.kbs"></svg>
            </span>
            <div class="card-title">
              <div class="card-name">{{ kb.name }}</div>
              <code class="card-id">{{ kb.id }}</code>
            </div>
          </div>
          <p class="card-desc">{{ kb.description || '暂无描述' }}</p>
          <div class="card-meta">
            <span class="meta-dot" :class="{ on: !!kb.weknora_kb_id }"></span>
            <span class="meta-text">{{ kb.weknora_kb_id ? `已接入 WeKnora · ${kb.weknora_kb_id}` : '未接入 WeKnora' }}</span>
          </div>
          <div v-if="isAdmin" class="card-acts">
            <n-button size="tiny" quaternary @click="openModal('kbs', kb)">编辑</n-button>
            <n-button size="tiny" quaternary type="error" @click="delItem('kbs', kb.id)">删除</n-button>
          </div>
        </article>
      </div>
      <n-empty v-else :description="keyword ? '没有匹配的知识库' : '还没有知识库'" class="res-empty" />

      <div class="res-sub">
        <div class="res-sub-head">
          <h2>WeKnora 数据集</h2>
          <span class="res-sub-count">{{ weknoraDatasets.length }}</span>
        </div>
        <div v-if="weknoraList.length" class="card-grid">
          <article v-for="d in weknoraList" :key="d.id" class="res-card">
            <div class="card-top">
              <span class="card-icon" :style="{ color: '#059669', background: '#ecfdf5' }">
                <svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.6" stroke-linecap="round" stroke-linejoin="round" v-html="ICON_PATHS.kbs"></svg>
              </span>
              <div class="card-title">
                <div class="card-name">{{ d.name }}</div>
                <code class="card-id">{{ d.id }}</code>
              </div>
            </div>
            <p class="card-desc">{{ d.description || '无描述' }}</p>
          </article>
        </div>
        <div v-else class="res-empty-plain">
          {{ weknoraError || (weknoraConfigured ? 'WeKnora 未返回数据集' : 'WeKnora 未配置（WEKNORA_MCP_TOKEN）') }}
        </div>
      </div>
    </section>

    <!-- SOP -->
    <section v-if="activeTab === 'sops'" class="res-section">
      <div class="res-toolbar">
        <n-input v-model:value="keyword" clearable size="small" placeholder="搜索名称、ID 或描述" class="res-search" />
        <span class="res-hint">关键流程固化为状态机或规程文档</span>
        <span class="res-spacer"></span>
        <n-button v-if="isAdmin" size="small" type="primary" @click="openModal('sops')">+ 新建 SOP</n-button>
      </div>
      <div v-if="sopList.length" class="card-grid">
        <article v-for="it in sopList" :key="it.id" class="res-card">
          <div class="card-top">
            <span class="card-icon" :style="{ color: '#d97706', background: '#fffbeb' }">
              <svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.6" stroke-linecap="round" stroke-linejoin="round" v-html="ICON_PATHS.sops"></svg>
            </span>
            <div class="card-title">
              <div class="card-name">{{ it.name }}</div>
              <code class="card-id">{{ it.id }}</code>
            </div>
          </div>
          <p class="card-desc">{{ it.description || '暂无描述' }}</p>
          <div v-if="it.content" class="card-content" @click.stop="toggleSopContent(it.id)">
            <div class="content-preview" :class="{ expanded: sopExpanded[it.id] }">{{ it.content }}</div>
            <span class="expand-btn">{{ sopExpanded[it.id] ? '收起' : '展开全文' }}</span>
          </div>
          <div v-if="isAdmin" class="card-acts">
            <n-button size="tiny" quaternary @click="openModal('sops', it)">编辑</n-button>
            <n-button size="tiny" quaternary type="error" @click="delItem('sops', it.id)">删除</n-button>
          </div>
        </article>
      </div>
      <n-empty v-else :description="keyword ? '没有匹配的 SOP' : '还没有 SOP'" class="res-empty" />
    </section>

    <!-- 连接器（管理员） -->
    <section v-if="isAdmin && activeTab === 'connectors'" class="res-section">
      <div class="res-toolbar">
        <n-input v-model:value="connectorFilter" clearable size="small" placeholder="按名称筛选" class="res-search" />
        <span class="res-hint">添加远程 MCP 后，可分配给指定用户。个人模式由成员授权，企业模式使用身份映射。</span>
        <span class="res-spacer"></span>
        <n-button size="small" secondary :loading="connectorLoading" @click="loadConnectors">刷新</n-button>
        <n-button size="small" type="primary" @click="openPresetGallery">从目录添加</n-button>
        <n-button size="small" secondary @click="openRemoteMcpModal">自定义添加</n-button>
      </div>
      <div v-if="filteredConnectors.length" class="connector-list">
        <article v-for="item in filteredConnectors" :key="item.id" class="connector-row-admin">
          <div class="connector-mark-sm">{{ item.name.slice(0,1).toUpperCase() }}</div>
          <div class="connector-info">
            <div class="connector-title-line">
              <strong>{{ item.name }}</strong>
              <n-tag size="small" round :bordered="false" :type="item.setupType || 'default'">{{ item.setupLabel || '配置状态待检查' }}</n-tag>
            </div>
            <div class="connector-sub">
              <code class="connector-id">{{ item.id }}</code>
              <span v-if="item.description" class="connector-desc-sm">{{ item.description }}</span>
            </div>
          </div>
          <div class="connector-acts">
            <n-button v-if="item.managedEnterprise" size="tiny" secondary @click="openEnterpriseDirectory">身份映射</n-button>
            <n-button size="tiny" secondary @click="openConnectorAssignments(item)">分配成员</n-button>
            <n-button size="tiny" secondary @click="openEditConnector(item)">编辑</n-button>
            <n-button size="tiny" quaternary type="error" @click="removeConnector(item)">删除</n-button>
          </div>
        </article>
      </div>
      <n-empty v-else-if="!connectorLoading" description="还没有连接器" class="res-empty">
        <template #extra>
          <n-button type="primary" size="small" @click="openRemoteMcpModal">添加一个</n-button>
        </template>
      </n-empty>
    </section>

    <!-- 编辑弹窗 -->
    <n-modal v-model:show="modalShow" preset="card" :title="modalTitle" style="width:640px;max-width:92vw">
      <n-form label-placement="left" :label-width="80" size="small">
        <n-form-item v-if="modalType === 'tools'" label="ID">
          <n-input :value="modalForm.id" disabled />
        </n-form-item>
        <n-form-item v-if="modalType !== 'skills' && !editing?.id" label="ID"><n-input v-model:value="modalForm.id" placeholder="唯一标识，如 my-skill" /></n-form-item>
        <n-form-item v-if="modalType !== 'skills'" label="名称"><n-input v-model:value="modalForm.name" :disabled="modalType === 'tools'" placeholder="显示名称" /></n-form-item>
        <n-form-item v-if="modalType !== 'skills'" label="描述"><n-input v-model:value="modalForm.description" type="textarea" :rows="2" /></n-form-item>
        <n-form-item v-if="modalType === 'tools'" label="需审批">
          <n-switch v-model:value="modalForm.needsApproval" />
          <template #extra>开启后，员工调用该工具将挂起等待人工审批（approve / reject），修改即时生效于引用该工具的员工</template>
        </n-form-item>
        <n-form-item v-if="modalType === 'kbs'" label="WeKnora 知识库">
          <n-select v-model:value="modalForm.weknora_kb_id" :options="weknoraOptions" clearable filterable placeholder="留空则停用该库检索" />
          <template v-if="weknoraError" #extra>
            <span style="color:#d03050">{{ weknoraError }}</span>
          </template>
        </n-form-item>
        <n-form-item v-if="modalType === 'skills'" label="技能文件">
          <n-upload
            :default-upload="false"
            accept=".zip"
            :max="1"
            @change="onSkillFileChange"
          >
            <n-button>选择 zip 文件</n-button>
          </n-upload>
          <template #extra>
            上传包含 SKILL.md 的 zip 压缩包（支持 scripts/ 等附属目录），
            id/名称/描述自动从 SKILL.md frontmatter 读取，同名技能自动覆盖更新
          </template>
        </n-form-item>
        <n-form-item v-if="modalType === 'skills' && skillFile" label=" ">
          <n-alert type="info" :title="'已选择：' + (skillFile.name || '')" style="width:100%">
            保存后将自动解析 SKILL.md 中的 name/description 并注册技能
          </n-alert>
        </n-form-item>
        <n-form-item v-if="modalType === 'sops'" label="内容"><n-input v-model:value="modalForm.content" type="textarea" :rows="8" /></n-form-item>

      </n-form>
      <template #footer>
        <n-space>
          <n-button @click="modalShow = false">取消</n-button>
          <n-button type="primary" @click="saveItem">保存</n-button>
        </n-space>
      </template>
    </n-modal>

    <!-- 预置连接器目录 -->
    <n-modal v-model:show="presetGalleryShow" preset="card" title="从目录添加连接器" style="width:680px;max-width:92vw">
      <n-spin :show="presetLoading">
        <div class="preset-list">
          <article v-for="preset in presets" :key="preset.id" class="preset-row">
            <div class="preset-mark">{{ preset.name.slice(0,1).toUpperCase() }}</div>
            <div class="preset-info">
              <strong>{{ preset.name }}</strong>
              <span>{{ preset.description }}</span>
            </div>
            <n-button
              size="small"
              :type="preset.already_added ? 'default' : 'primary'"
              :disabled="preset.already_added"
              :loading="addingPresetId === preset.id"
              @click="addPreset(preset)"
            >{{ preset.already_added ? '已添加' : '添加' }}</n-button>
          </article>
        </div>
      </n-spin>
      <template #footer><n-button @click="presetGalleryShow = false">关闭</n-button></template>
    </n-modal>

    <!-- 添加远程 MCP -->
    <n-modal v-model:show="remoteMcpModalShow" preset="card" title="添加远程 MCP" style="width:560px;max-width:92vw">
      <n-form label-placement="top" size="small">
        <n-form-item label="连接器名称"><n-input v-model:value="remoteMcpForm.name" placeholder="例如 Notion、Linear 或内部知识库" /></n-form-item>
        <n-form-item v-if="remoteMcpForm.authType === 'uniconnect_rest'" label="业务服务"><n-select v-model:value="providerUrl" :options="providerOptions" placeholder="选择服务端已登记的业务服务" /></n-form-item>
        <n-form-item v-else-if="!['uniconnect_zhiying', 'uniconnect_zhiying_enterprise'].includes(remoteMcpForm.authType)" label="MCP 地址"><n-input v-model:value="remoteMcpForm.url" placeholder="https://mcp.example.com/mcp" /></n-form-item>
        <n-form-item label="说明"><n-input v-model:value="remoteMcpForm.description" type="textarea" :rows="2" /></n-form-item>
        <n-form-item label="用户认证">
          <n-radio-group v-model:value="remoteMcpForm.authType">
            <n-space>
              <n-radio value="uniconnect_rest">UniConnect 业务账号</n-radio>
              <n-radio value="uniconnect_zhiying_enterprise">知应工单（企业身份自动匹配）</n-radio>
              <n-radio value="uniconnect_zhiying">知应工单（用户自助绑定）</n-radio>
              <n-radio value="oauth2">OAuth 2.0 授权</n-radio>
              <n-radio value="personal_access_token">个人访问令牌（UniConnect 等）</n-radio>
            </n-space>
          </n-radio-group>
        </n-form-item>
        <n-form-item v-if="remoteMcpForm.authType === 'uniconnect_zhiying_enterprise'" label="工单权限">
          <n-checkbox v-model:checked="remoteMcpForm.workflow">启用指南中的工单工作流</n-checkbox>
        </n-form-item>
        <n-alert type="info" :show-icon="false">
          <template v-if="remoteMcpForm.authType === 'uniconnect_rest'">成员分别绑定个人密钥。仅支持服务端登记的只读 REST 工具。</template>
          <template v-else-if="remoteMcpForm.authType === 'uniconnect_zhiying_enterprise'">使用企业身份自动匹配知应账号，成员无需绑定个人密钥。需先完成知应企业委托配置。</template>
          <template v-else-if="remoteMcpForm.authType === 'uniconnect_zhiying'">使用服务器预设的知应虚拟服务。成员只需验证知应个人密钥，系统自动维护网关授权。</template>
          <template v-else-if="remoteMcpForm.authType === 'personal_access_token'">成员在「连接器 → 详情」分别绑定本人的网关令牌。请勿使用共享令牌。</template>
          <template v-else>每位成员分别登录授权。</template>
          {{ remoteMcpForm.authType === 'uniconnect_zhiying_enterprise' && remoteMcpForm.workflow
            ? '支持咨询、查询、提交和验收。提交与验收须经平台审批，知应管理员可查询全平台。请先启用知应端工作流。'
            : '初始策略只开放只读工具。保存后再分配给指定成员。' }}
        </n-alert>
      </n-form>
      <template #footer><n-space><n-button @click="remoteMcpModalShow = false">取消</n-button><n-button type="primary" :loading="remoteMcpSaving" @click="saveRemoteMcp">添加</n-button></n-space></template>
    </n-modal>

    <!-- 编辑连接器 -->
    <n-modal v-model:show="editConnectorShow" preset="card" title="编辑连接器" style="width:620px;max-width:92vw">
      <n-form label-placement="left" :label-width="80" size="small">
        <n-form-item label="名称"><n-input v-model:value="editConnectorForm.name" /></n-form-item>
        <n-form-item label="描述"><n-input v-model:value="editConnectorForm.description" type="textarea" :rows="2" /></n-form-item>
        <n-form-item v-if="editIsEnterprise" label="工单权限">
          <n-checkbox v-model:checked="editDeskWorkflow">启用咨询、提交和验收，写入须经平台审批</n-checkbox>
        </n-form-item>
        <n-form-item label="配置 JSON"><n-input v-model:value="editConnectorForm.config" type="textarea" :rows="6" placeholder='{"transport":"http","url":"https://.../mcp","auth_type":"oauth2"}' /></n-form-item>
      </n-form>
      <template #footer><n-space><n-button @click="editConnectorShow = false">取消</n-button><n-button type="primary" @click="saveEditConnector">保存</n-button></n-space></template>
    </n-modal>

    <n-modal v-model:show="directoryShow" preset="card" title="知应企业身份映射" style="width:660px;max-width:92vw">
      <n-spin :show="directoryBusy">
        <p class="connector-help">当前租户使用 {{ directoryKindLabel }} 匹配知应账号。映射由管理员维护，成员无需个人授权。</p>
        <p class="connector-help">身份来源 {{ directorySource || '未配置' }}</p>
        <div v-for="row in directoryRows" :key="row.value" class="assignment-item">
          <span>{{ row.value }} → {{ row.username }}（ID {{ row.account_id }}）</span>
          <n-button size="tiny" type="error" quaternary @click="deleteDirectory(row)">删除</n-button>
        </div>
        <n-empty v-if="!directoryRows.length" description="尚无身份映射" />
        <n-form label-placement="top" size="small" style="margin-top:16px">
          <n-form-item :label="directoryKindLabel">
            <n-select v-if="directoryKind === 'platform_user_id'" v-model:value="directoryValue" :options="directoryUsers" filterable placeholder="选择平台用户" />
            <n-input v-else v-model:value="directoryValue" :placeholder="directoryKind === 'phone_number' ? '+8613800000000' : '企业工号'" />
          </n-form-item>
          <n-form-item label="知应账号 ID">
            <n-input-number v-model:value="directoryAccount" :min="1" :precision="0" placeholder="知应用户的数字 ID" style="width:100%" />
          </n-form-item>
          <n-button type="primary" :disabled="!directoryValue || !directoryAccount" @click="createDirectory">添加映射</n-button>
          <n-form-item label="批量导入" style="margin-top:16px">
            <n-input v-model:value="directoryImport" type="textarea" :rows="4" placeholder="每行填写身份值,知应账号ID，每批最多 200 行" />
          </n-form-item>
          <n-button :disabled="!directoryImport.trim()" @click="importDirectory">导入映射</n-button>
          <p v-if="directoryImportResult" class="connector-help">{{ directoryImportResult }}</p>
        </n-form>
      </n-spin>
      <template #footer><n-button @click="directoryShow = false">关闭</n-button></template>
    </n-modal>

    <!-- 分配成员 -->
    <n-modal v-model:show="assignmentModalShow" preset="card" :title="`分配连接器 · ${assignmentTarget?.name || ''}`" style="width:560px;max-width:92vw">
      <p class="connector-help">勾选的用户可以使用该连接器。个人授权模式需要成员绑定账号，企业模式自动匹配。</p>
      <n-spin :show="assignmentLoading">
        <div v-if="assignmentUsers.length" class="assignment-list">
          <div v-for="user in assignmentUsers" :key="user.id" class="assignment-item">
            <n-checkbox v-model:checked="user.granted" :disabled="user.status !== 'active' && !user.granted">
              <span class="assign-name">{{ user.username }}</span>
              <span class="assign-id">{{ user.org_name || '未设置部门' }}{{ user.status === 'active' ? '' : ' · 已停用' }}</span>
            </n-checkbox>
            <n-button v-if="assignmentTarget?.managedEnterprise" size="tiny" quaternary @click="resetEnterprise(user)">重置网关授权</n-button>
          </div>
        </div>
        <n-empty v-else description="当前租户没有可分配的启用用户" />
      </n-spin>
      <template #footer><n-space><n-button @click="assignmentModalShow = false">取消</n-button><n-button type="primary" :disabled="assignmentLoading" :loading="assignmentSaving" @click="saveAssignments">保存分配</n-button></n-space></template>
    </n-modal>

    <!-- 查看技能详情弹窗 -->
    <n-modal v-model:show="viewSkillModalShow" preset="card" title="技能内容" style="width:720px;max-width:92vw">
      <div class="skill-detail">
        <div class="skill-detail-name">{{ viewSkill?.name }}</div>
        <div class="skill-detail-id">ID: {{ viewSkill?.id }}</div>
        <div class="skill-detail-desc">{{ viewSkill?.description }}</div>
        <div class="skill-detail-label">SKILL.md 内容</div>
        <pre class="skill-detail-content">{{ skillContent || '（暂无内容，技能文件可能不存在）' }}</pre>
      </div>
      <template #footer>
        <n-space>
          <n-button @click="viewSkillModalShow = false">关闭</n-button>
          <n-button v-if="isAdmin && viewSkill?.is_custom" type="primary" @click="openModal('skills', viewSkill); viewSkillModalShow = false">编辑</n-button>
        </n-space>
      </template>
    </n-modal>


  </div>
</template>

<script setup>
import { ref, reactive, computed, onMounted } from 'vue'
import { useRoute } from 'vue-router'
import { useMessage, useDialog } from 'naive-ui'
import { useAuthStore } from '../stores/auth.js'
import api from '../api.js'

defineOptions({ name: 'ResourcesView' })

const message = useMessage()
const dialog = useDialog()
const route = useRoute()
const auth = useAuthStore()
const isAdmin = computed(() => auth.isAdmin)

const catalog = ref({})
const weknoraDatasets = ref([])
const weknoraError = ref('')
const weknoraConfigured = ref(true)
const activeTab = ref('skills')
const keyword = ref('')
const sopExpanded = reactive({})

const ICON_PATHS = {
  skills: '<path d="M12 3l1.9 5.1L19 10l-5.1 1.9L12 17l-1.9-5.1L5 10l5.1-1.9L12 3z"/><path d="M19 15l.8 2.2L22 18l-2.2.8L19 21l-.8-2.2L16 18l2.2-.8L19 15z"/>',
  tools: '<path d="M14.7 6.3a4 4 0 0 0-5.4 5.4L4 17v3h3l5.3-5.3a4 4 0 0 0 5.4-5.4l-2.6 2.6-2.3-.7-.7-2.3 2.6-2.6z"/>',
  kbs: '<path d="M6.5 2H20v20H6.5A2.5 2.5 0 0 1 4 19.5v-15A2.5 2.5 0 0 1 6.5 2z"/><path d="M4 19.5A2.5 2.5 0 0 1 6.5 17H20"/>',
  sops: '<path d="M9 5H7a2 2 0 0 0-2 2v12a2 2 0 0 0 2 2h10a2 2 0 0 0 2-2V7a2 2 0 0 0-2-2h-2"/><rect x="9" y="3" width="6" height="4" rx="1"/><path d="M9 13l2 2 4-4"/>',
  connectors: '<path d="M10 13a5 5 0 0 0 7.5.5l3-3a5 5 0 0 0-7-7l-1.7 1.7"/><path d="M14 11a5 5 0 0 0-7.5-.5l-3 3a5 5 0 0 0 7 7l1.7-1.7"/>',
}

const tabs = computed(() => {
  const items = [
    { key: 'skills', label: '技能', count: catalog.value.skills?.length || 0, color: '#2563eb', soft: '#eff6ff', icon: ICON_PATHS.skills },
    { key: 'tools', label: '工具', count: catalog.value.tools?.length || 0, color: '#7c3aed', soft: '#f5f3ff', icon: ICON_PATHS.tools },
    { key: 'kbs', label: '知识库', count: catalog.value.knowledge_bases?.length || 0, color: '#059669', soft: '#ecfdf5', icon: ICON_PATHS.kbs },
    { key: 'sops', label: 'SOP', count: catalog.value.sops?.length || 0, color: '#d97706', soft: '#fffbeb', icon: ICON_PATHS.sops },
  ]
  if (isAdmin.value) {
    items.push({ key: 'connectors', label: '连接器', count: connectors.value.length, color: '#0891b2', soft: '#ecfeff', icon: ICON_PATHS.connectors })
  }
  return items
})

function switchTab(key) {
  activeTab.value = key
  keyword.value = ''
}

function matchesKeyword(item) {
  const q = keyword.value.trim().toLowerCase()
  if (!q) return true
  return `${item.name || ''} ${item.id || ''} ${item.description || ''}`.toLowerCase().includes(q)
}
const skillList = computed(() => (catalog.value.skills || []).filter(matchesKeyword))
const toolList = computed(() => (catalog.value.tools || []).filter(matchesKeyword))
const kbList = computed(() => (catalog.value.knowledge_bases || []).filter(matchesKeyword))
const sopList = computed(() => (catalog.value.sops || []).filter(matchesKeyword))
const weknoraList = computed(() => (weknoraDatasets.value || []).filter(matchesKeyword))

const modalShow = ref(false)
const viewSkillModalShow = ref(false)
const modalType = ref('')
const editing = ref(null)
const viewSkill = ref(null)
const skillContent = ref('')
const skillFile = ref(null)
const modalForm = reactive({ id: '', name: '', description: '', weknora_kb_id: '', content: '', config: '', title: '', keywords: '', needsApproval: false })
const weknoraOptions = computed(() => (weknoraDatasets.value || []).map(d => ({
  label: `${d.name}（${d.id}）`,
  value: d.id,
})))
const modalTitleMap = {
  skills: '技能', tools: '工具', sops: 'SOP', kbs: '知识库',
}
const modalTitle = ref('')

function onSkillFileChange({ file }) {
  skillFile.value = file.file || file
}

function toggleSopContent(id) { sopExpanded[id] = !sopExpanded[id] }


async function viewSkillContent(skill) {
  viewSkill.value = skill
  skillContent.value = ''
  try {
    const { data } = await api.get(`/admin/skills/${skill.id}/content`)
    skillContent.value = data.content || '（技能文件无内容）'
  } catch {
    skillContent.value = '（无法读取技能内容）'
  }
  viewSkillModalShow.value = true
}

async function loadCatalog() {
  try {
    const { data } = await api.get(isAdmin.value ? '/admin/catalog' : '/catalog')
    catalog.value = data
  } catch {}
}

async function loadWeKnoraDatasets() {
  if (!auth.isAdmin) return
  try {
    const { data } = await api.get('/admin/weknora/datasets')
    weknoraDatasets.value = data.datasets || []
    weknoraConfigured.value = !!data.configured
    weknoraError.value = data.error || ''
  } catch (e) {
    weknoraDatasets.value = []
    weknoraConfigured.value = false
    weknoraError.value = e.response?.data?.error || e.message || '加载失败'
  }
}


async function openModal(type, item = null) {
  modalType.value = type
  editing.value = item
  modalTitle.value = (item ? '编辑' : '新建') + modalTitleMap[type]
  Object.keys(modalForm).forEach(k => modalForm[k] = '')
  modalForm.needsApproval = false
  skillFile.value = null
  if (item) {
    modalForm.id = item.id || ''
    modalForm.name = item.name || ''
    modalForm.description = item.description || ''
    modalForm.weknora_kb_id = item.weknora_kb_id || ''
    modalForm.content = item.content || ''
    modalForm.needsApproval = !!item.needs_approval
    modalForm.config = typeof item.config === 'string' ? item.config : JSON.stringify(item.config, null, 2)
    modalForm.title = item.title || ''
    modalForm.keywords = Array.isArray(item.keywords) ? item.keywords.join(', ') : (item.keywords || '')
  }
  // 技能编辑时先加载现有 SKILL.md 内容，便于直接改内容保存
  if (type === 'skills' && item) {
    try {
      const { data } = await api.get(`/admin/skills/${item.id}/content`)
      modalForm.content = data.content || ''
    } catch {}
  }
  modalShow.value = true
}

async function saveItem() {
  const type = modalType.value
  const isEdit = !!editing.value

  // 技能类型：走 zip 上传接口
  if (type === 'skills') {
    if (skillFile.value) {
      const formData = new FormData()
      formData.append('file', skillFile.value.file?.file || skillFile.value)
      try {
        const { data } = await api.post('/admin/skills/upload', formData, {
          headers: { 'Content-Type': 'multipart/form-data' },
        })
        if (data.error) { message.error(data.error); return }
        message.success('技能已上传：' + (data.name || data.id))
        modalShow.value = false
        await loadCatalog()
      } catch (e) { message.error('上传失败：' + (e.response?.data?.error || e.message)) }
      return
    }
    // 没选择 zip：编辑自定义技能时直接保存 SKILL.md 内容
    if (isEdit) {
      try {
        const { data } = await api.put(`/admin/skills/${editing.value.id}/content`, { content: modalForm.content })
        if (data.error) { message.error(data.error); return }
        message.success('技能内容已更新')
        modalShow.value = false
        await loadCatalog()
      } catch (e) { message.error('保存失败：' + (e.response?.data?.error || e.message)) }
      return
    }
    message.warning('新建技能请选择 zip 文件')
    return
  }

  // 工具类型：编辑元信息 + 审批策略（后端同步重算受影响员工 interrupt_on）
  if (type === 'tools') {
    if (!isEdit) return
    try {
      const { data } = await api.put(`/admin/tools/${editing.value.id}`, {
        description: modalForm.description,
        needs_approval: modalForm.needsApproval ? ['approve', 'reject'] : null,
      })
      if (data.error) { message.error(data.error); return }
      message.success('已更新')
      modalShow.value = false
      await loadCatalog()
    } catch (e) { message.error('保存失败：' + (e.response?.data?.error || e.message)) }
    return
  }

  const base = type === 'kbs' ? `/admin/knowledge-bases` : `/admin/${type}`
  const payload = { ...modalForm }
  if (type === 'kbs') payload.weknora_kb_id ||= ''
  delete payload.needsApproval // 仅工具编辑弹窗使用的本地状态
  try {
    if (isEdit) {
      await api.put(`${base}/${editing.value.id}`, payload)
    } else {
      await api.post(base, payload)
    }
    message.success(isEdit ? '已更新' : '已创建')
    modalShow.value = false
    await loadCatalog()
  } catch (e) { message.error('保存失败：' + (e.response?.data?.error || e.message)) }
}

function delItem(type, id) {
  dialog.warning({
    title: '删除', content: '确认删除？该操作不可恢复。',
    positiveText: '删除', negativeText: '取消',
    onPositiveClick: async () => {
      try {
        const base = type === 'kbs' ? `/admin/knowledge-bases` : `/admin/${type}`
        await api.delete(`${base}/${id}`)
        message.success('已删除')
        await loadCatalog()
      } catch (e) { message.error('删除失败：' + (e.response?.data?.error || e.message)) }
    },
  })
}


// ---- 连接器管理（admin only）----
const connectors = ref([])
const connectorLoading = ref(false)
const connectorFilter = ref('')
const filteredConnectors = computed(() => {
  const q = connectorFilter.value.trim().toLowerCase()
  return connectors.value.filter(c => !q || `${c.name} ${c.id} ${c.description}`.toLowerCase().includes(q))
})

const remoteMcpModalShow = ref(false)
const remoteMcpSaving = ref(false)
const remoteMcpForm = reactive({ name: '', url: '', description: '', authType: 'oauth2', workflow: false })

const editConnectorShow = ref(false)
const editConnectorTarget = ref(null)
const editConnectorForm = reactive({ name: '', description: '', config: '' })
const editIsEnterprise = computed(() => {
  try { return JSON.parse(editConnectorForm.config).auth_type === 'uniconnect_zhiying_enterprise' }
  catch { return false }
})
const editDeskWorkflow = computed({
  get() {
    try { return JSON.parse(editConnectorForm.config).tool_policy?.mode === 'desk_workflow' }
    catch { return false }
  },
  set(enabled) {
    try {
      const config = JSON.parse(editConnectorForm.config)
      config.tool_policy = { mode: enabled ? 'desk_workflow' : 'read_only' }
      editConnectorForm.config = JSON.stringify(config, null, 2)
    } catch { /* JSON 正在编辑时保留原文 */ }
  },
})

const assignmentModalShow = ref(false)
const assignmentLoading = ref(false)
const assignmentSaving = ref(false)
const assignmentTarget = ref(null)
const assignmentUsers = ref([])

async function loadConnectors() {
  if (!auth.isAdmin) return
  connectorLoading.value = true
  try {
    const { data } = await api.get('/admin/catalog')
    connectors.value = await Promise.all((data.connectors || []).map(async item => {
      try {
        const { data: setup } = await api.get(`/connectors/${encodeURIComponent(item.id)}/oauth-app`)
        const missing = []
        if (setup.oauth_enabled && !setup.callback_url) missing.push('回调地址')
        if (setup.oauth_enabled && !setup.configured) missing.push('OAuth App')
        return { ...item, setupType: missing.length ? 'warning' : 'info',
          managedEnterprise: setup.managed_enterprise,
          setupLabel: setup.managed_enterprise ? '知应企业身份匹配' : setup.managed_rest ? '业务账号自助绑定' : setup.managed_desk ? '知应自助绑定' : !setup.oauth_enabled ? '无需个人 OAuth' : missing.length ? `待配置：${missing.join('、')}` : '可发起授权（未验证连通性）' }
      } catch {
        return { ...item, setupType: 'warning', setupLabel: '配置状态读取失败' }
      }
    }))
  } catch (error) {
    message.error(error.response?.data?.detail || '连接器列表读取失败')
  } finally { connectorLoading.value = false }
}

const presetGalleryShow = ref(false)
const presetLoading = ref(false)
const presets = ref([])
const addingPresetId = ref('')

async function openPresetGallery() {
  presetGalleryShow.value = true
  presetLoading.value = true
  try {
    const { data } = await api.get('/admin/connector-presets')
    presets.value = data.presets || []
  } catch (e) {
    message.error('目录读取失败：' + (e.response?.data?.detail || e.message))
  } finally {
    presetLoading.value = false
  }
}

async function addPreset(preset) {
  addingPresetId.value = preset.id
  try {
    await api.post(`/admin/connector-presets/${encodeURIComponent(preset.id)}/add`)
    message.success(`已添加 ${preset.name}；现在可以分配给成员`)
    preset.already_added = true
    await loadConnectors()
  } catch (e) {
    message.error('添加失败：' + (e.response?.data?.detail || e.message))
  } finally {
    addingPresetId.value = ''
  }
}

const providerOptions = ref([])
const providerUrl = ref(null)
function openRemoteMcpModal() {
  providerUrl.value = null
  providerOptions.value = []
  api.get('/connectors/managed/providers').then(({ data }) => { providerOptions.value = data })
    .catch(() => message.warning('无法读取 UniConnect 业务配置'))
  Object.assign(remoteMcpForm, { name: '', url: '', description: '', authType: 'oauth2', workflow: false })
  remoteMcpModalShow.value = true
}

async function saveRemoteMcp() {
  const name = remoteMcpForm.name.trim()
  let url = remoteMcpForm.url.trim()
  const managed = ['uniconnect_zhiying', 'uniconnect_zhiying_enterprise'].includes(remoteMcpForm.authType)
  if (!name) { message.warning('请填写连接器名称'); return }
  if (remoteMcpForm.authType === 'uniconnect_rest') {
    if (!providerUrl.value) { message.warning('请先选择业务服务'); return }
    url = providerUrl.value
  } else if (!managed) {
    try { if (new URL(url).protocol !== 'https:') { message.error('地址必须使用 HTTPS'); return } } catch { message.error('地址格式无效'); return }
  }
  remoteMcpSaving.value = true
  try {
    if (managed) url = (await api.get('/connectors/managed/zhiying/settings')).data.url
    const mode = remoteMcpForm.authType === 'uniconnect_zhiying_enterprise' && remoteMcpForm.workflow ? 'desk_workflow' : 'read_only'
    await api.post('/admin/connectors', { name, description: remoteMcpForm.description.trim(), config: { transport: 'http', url, auth_type: remoteMcpForm.authType, tool_policy: { mode } } })
    message.success('已添加；现在可以分配给成员')
    remoteMcpModalShow.value = false
    await loadConnectors()
  } catch (e) { message.error('添加失败：' + (e.response?.data?.detail || e.message)) } finally { remoteMcpSaving.value = false }
}

async function openEditConnector(item) {
  editConnectorTarget.value = item
  editConnectorForm.name = item.name || ''
  editConnectorForm.description = item.description || ''
  try {
    const { data } = await api.get(`/admin/connectors/${encodeURIComponent(item.id)}`)
    editConnectorForm.config = typeof data.config === 'string' ? data.config : JSON.stringify(data.config ?? {}, null, 2)
  } catch { editConnectorForm.config = '' }
  editConnectorShow.value = true
}

async function saveEditConnector() {
  if (!editConnectorTarget.value) return
  let config
  try { config = editConnectorForm.config ? JSON.parse(editConnectorForm.config) : {} } catch { message.error('配置 JSON 格式错误'); return }
  try {
    await api.put(`/admin/connectors/${encodeURIComponent(editConnectorTarget.value.id)}`, { name: editConnectorForm.name, description: editConnectorForm.description, config })
    message.success('已更新'); editConnectorShow.value = false; await loadConnectors()
  } catch (e) { message.error('保存失败：' + (e.response?.data?.detail || e.message)) }
}

async function removeConnector(item) {
  if (!window.confirm(`删除连接器"${item.name}"？已分配给成员的授权也会被清除。`)) return
  try { await api.delete(`/admin/connectors/${encodeURIComponent(item.id)}`); message.success('已删除'); await loadConnectors() }
  catch (e) { message.error('删除失败：' + (e.response?.data?.detail || e.message)) }
}

const directoryShow = ref(false)
const directoryBusy = ref(false)
const directoryKind = ref('')
const directorySource = ref('')
const directoryRows = ref([])
const directoryUsers = ref([])
const directoryValue = ref('')
const directoryAccount = ref(null)
const directoryImport = ref('')
const directoryImportResult = ref('')
const directoryKindLabel = computed(() => ({
  employee_number: '企业工号', phone_number: '已验证手机号', platform_user_id: '平台用户',
}[directoryKind.value] || '企业身份'))
const directoryPath = '/connectors/managed/zhiying/directory'

async function refreshDirectory() {
  const { data } = await api.get(directoryPath)
  directoryKind.value = data.kind
  directorySource.value = data.issuer
  directoryRows.value = data.items
  if (data.kind === 'platform_user_id') {
    const { data: users } = await api.get('/admin/users')
    directoryUsers.value = users.filter(u => u.status === 'active').map(u => ({ label: u.username, value: u.id }))
  }
}

async function openEnterpriseDirectory() {
  directoryShow.value = true
  directoryRows.value = []
  directoryValue.value = ''
  directoryAccount.value = null
  directoryImport.value = ''; directoryImportResult.value = ''
  directoryBusy.value = true
  try { await refreshDirectory() }
  catch (e) { message.error(e.response?.data?.detail || '身份目录读取失败') }
  finally { directoryBusy.value = false }
}

async function createDirectory() {
  directoryBusy.value = true
  try {
    await api.post(directoryPath, { value: directoryValue.value.trim(), account_id: directoryAccount.value })
    directoryValue.value = ''; directoryAccount.value = null
    await refreshDirectory()
    message.success('映射已添加')
  } catch (e) { message.error(e.response?.data?.detail || '添加映射失败') }
  finally { directoryBusy.value = false }
}

async function importDirectory() {
  const lines = directoryImport.value.trim().split(/\r?\n/).filter(line => line.trim())
  const entries = lines.map(line => {
    const parts = line.split(',').map(part => part.trim())
    return parts.length === 2 && /^\d+$/.test(parts[1]) ? { value: parts[0], account_id: Number(parts[1]) } : null
  })
  if (!entries.length || entries.length > 200 || entries.some(row => !row || !row.value || !Number.isSafeInteger(row.account_id) || row.account_id < 1)) {
    message.warning('请按每行 身份值,知应账号ID 填写，最多 200 行')
    return
  }
  directoryBusy.value = true
  try {
    const { data } = await api.post(directoryPath + '/import', { entries })
    directoryImportResult.value = `成功 ${data.created} 条，失败 ${data.failures.length} 条` +
      (data.failures.length ? '。' + data.failures.map(f => `第 ${f.row} 行：${f.error}`).join('；') : '')
    if (!data.failures.length) directoryImport.value = ''
    await refreshDirectory()
  } catch (e) { message.error(e.response?.data?.detail || '导入失败') }
  finally { directoryBusy.value = false }
}

async function deleteDirectory(row) {
  if (!window.confirm('删除此身份映射？相关用户将立即失去该账号的访问权限。')) return
  directoryBusy.value = true
  try {
    await api.delete(directoryPath, { data: { value: row.value } })
    await refreshDirectory()
    message.success('映射已删除')
  } catch (e) { message.error(e.response?.data?.detail || '删除映射失败') }
  finally { directoryBusy.value = false }
}

async function openConnectorAssignments(connector) {
  assignmentTarget.value = connector; assignmentModalShow.value = true; assignmentLoading.value = true; assignmentUsers.value = []
  try {
    const [{ data: allUsers }, { data: assigned }] = await Promise.all([api.get('/admin/users'), api.get(`/admin/connectors/${encodeURIComponent(connector.id)}/assignments`)])
    const tenantId = String(auth.user?.tenant_id || 'default')
    const granted = new Set(assigned.user_ids || [])
    assignmentUsers.value = (allUsers || []).filter(u => String(u.tenant_id || 'default') === tenantId).map(u => ({ ...u, granted: granted.has(u.id) }))
  } catch (e) { assignmentModalShow.value = false; message.error('读取分配失败：' + (e.response?.data?.detail || e.message)) } finally { assignmentLoading.value = false }
}

async function resetEnterprise(user) {
  if (!window.confirm(`重置 ${user.username} 的知应网关授权？下次使用时将重新校验身份。`)) return
  try {
    await api.post(`/connectors/${encodeURIComponent(assignmentTarget.value.id)}/enterprise/reset`, { user_id: user.id })
    message.success('网关授权已重置')
  } catch (e) { message.error(e.response?.data?.detail || '重置失败') }
}

async function saveAssignments() {
  if (!assignmentTarget.value) return
  assignmentSaving.value = true
  try {
    const user_ids = assignmentUsers.value.filter(u => u.granted).map(u => u.id)
    await api.put(`/admin/connectors/${encodeURIComponent(assignmentTarget.value.id)}/assignments`, { user_ids })
    message.success(`已分配给 ${user_ids.length} 位用户`); assignmentModalShow.value = false
  } catch (e) { message.error('保存失败：' + (e.response?.data?.detail || e.message)) } finally { assignmentSaving.value = false }
}

onMounted(() => {
  if (route.query.tab) activeTab.value = String(route.query.tab)
  loadCatalog()
  loadConnectors()
  loadWeKnoraDatasets()
})
</script>

<style scoped>
.res-page { padding: 24px 28px 48px; height: 100%; overflow-y: auto; }

/* ---------- 页头 ---------- */
.res-head { margin-bottom: 18px; }
.res-head-title { font-size: 20px; font-weight: 700; color: #0f172a; letter-spacing: -0.01em; }
.res-head-sub { margin-top: 6px; font-size: 13px; color: #64748b; line-height: 1.6; }

/* ---------- 分类切换 ---------- */
.res-tiles {
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(180px, 1fr));
  gap: 12px;
  margin-bottom: 20px;
}
.res-tile {
  display: flex;
  align-items: center;
  gap: 12px;
  padding: 14px 16px;
  background: #fff;
  border: 1px solid #e2e8f0;
  border-radius: 12px;
  cursor: pointer;
  text-align: left;
  font: inherit;
  transition: transform 0.18s ease, box-shadow 0.18s ease, border-color 0.18s ease;
}
.res-tile:hover { transform: translateY(-2px); box-shadow: 0 8px 22px rgba(15,23,42,0.07); border-color: #cbd5e1; }
.res-tile.active { border-color: #93c5fd; box-shadow: 0 0 0 3px rgba(59,130,246,0.12), 0 8px 22px rgba(15,23,42,0.06); }
.tile-icon {
  width: 40px; height: 40px;
  border-radius: 11px;
  display: grid; place-items: center;
  flex-shrink: 0;
}
.tile-body { display: flex; flex-direction: column; gap: 2px; min-width: 0; }
.tile-count { font-size: 20px; font-weight: 700; color: #0f172a; line-height: 1.15; }
.tile-label { font-size: 12px; color: #64748b; }

/* ---------- 工具栏 ---------- */
.res-toolbar { display: flex; align-items: center; gap: 12px; margin-bottom: 16px; flex-wrap: wrap; }
.res-search { width: 240px; }
.res-hint { font-size: 12px; color: #94a3b8; }
.res-spacer { flex: 1; }

/* ---------- 资源卡片 ---------- */
.card-grid { display: grid; grid-template-columns: repeat(auto-fill, minmax(300px, 1fr)); gap: 14px; }
.res-card {
  display: flex;
  flex-direction: column;
  gap: 10px;
  padding: 16px;
  background: #fff;
  border: 1px solid #e2e8f0;
  border-radius: 14px;
  box-shadow: 0 1px 2px rgba(15,23,42,0.04);
  transition: transform 0.18s ease, box-shadow 0.18s ease, border-color 0.18s ease;
}
.res-card:hover { transform: translateY(-2px); border-color: #cbd5e1; box-shadow: 0 12px 28px -10px rgba(15,23,42,0.16); }
.card-top { display: flex; align-items: center; gap: 10px; }
.card-icon {
  width: 36px; height: 36px;
  border-radius: 10px;
  display: grid; place-items: center;
  flex-shrink: 0;
}
.card-title { flex: 1; min-width: 0; }
.card-name { font-size: 14px; font-weight: 600; color: #0f172a; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.card-id {
  display: block;
  margin-top: 2px;
  font-family: var(--font-mono);
  font-size: 11px;
  color: #94a3b8;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}
.card-desc {
  flex: 1;
  font-size: 13px;
  color: #64748b;
  line-height: 1.6;
  display: -webkit-box;
  -webkit-line-clamp: 3;
  -webkit-box-orient: vertical;
  overflow: hidden;
}
.card-meta { display: flex; align-items: center; gap: 7px; font-size: 12px; color: #64748b; }
.meta-dot { width: 6px; height: 6px; border-radius: 50%; background: #cbd5e1; flex-shrink: 0; }
.meta-dot.on { background: #10b981; box-shadow: 0 0 0 3px rgba(16,185,129,0.16); }
.meta-text { min-width: 0; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.card-content {
  padding: 10px 12px;
  background: #f8fafc;
  border: 1px solid #f1f5f9;
  border-radius: 10px;
  cursor: pointer;
}
.content-preview {
  font-size: 12px;
  color: #475569;
  line-height: 1.7;
  white-space: pre-wrap;
  max-height: 78px;
  overflow: hidden;
  transition: max-height 0.25s ease;
}
.content-preview.expanded { max-height: 2000px; }
.expand-btn { font-size: 11px; font-weight: 500; color: #2563eb; cursor: pointer; margin-top: 6px; display: inline-block; }
.expand-btn:hover { text-decoration: underline; }
.card-acts { display: flex; gap: 4px; padding-top: 10px; border-top: 1px solid #f1f5f9; }

/* ---------- 子分区 ---------- */
.res-sub { margin-top: 28px; }
.res-sub-head { display: flex; align-items: center; gap: 8px; margin-bottom: 14px; }
.res-sub-head h2 { font-size: 15px; font-weight: 600; color: #0f172a; }
.res-sub-count {
  padding: 1px 8px;
  border-radius: 999px;
  background: #f1f5f9;
  color: #64748b;
  font-size: 11px;
  font-weight: 600;
}

/* ---------- 空态 ---------- */
.res-empty {
  padding: 36px 0;
  background: #fff;
  border: 1px dashed #e2e8f0;
  border-radius: 14px;
}
.res-empty-plain { padding: 28px; text-align: center; color: #94a3b8; font-size: 13px; background: #fff; border: 1px dashed #e2e8f0; border-radius: 14px; }

/* ---------- 技能详情弹窗 ---------- */
.skill-detail { padding: 4px 0; }
.skill-detail-name { font-size: 16px; font-weight: 600; color: #0f172a; margin-bottom: 4px; }
.skill-detail-id { font-size: 12px; color: #94a3b8; margin-bottom: 8px; }
.skill-detail-desc { font-size: 13px; color: #64748b; margin-bottom: 16px; line-height: 1.5; }
.skill-detail-label { font-size: 12px; font-weight: 600; color: #475569; margin-bottom: 8px; }
.skill-detail-content { font-size: 13px; color: #0f172a; line-height: 1.7; background: #f8fafc; border: 1px solid #e2e8f0; border-radius: 8px; padding: 16px; white-space: pre-wrap; word-break: break-word; max-height: 480px; overflow: auto; }

/* ---------- 连接器列表 ---------- */
.connector-list { background: #fff; border: 1px solid #e2e8f0; border-radius: 14px; overflow: hidden; box-shadow: 0 1px 2px rgba(15,23,42,0.04); }
.connector-row-admin { display: grid; grid-template-columns: 40px minmax(0,1fr) auto; align-items: center; gap: 14px; padding: 14px 18px; border-bottom: 1px solid #f1f5f9; transition: background 0.15s ease; }
.connector-row-admin:last-child { border-bottom: 0; }
.connector-row-admin:hover { background: #f8fafc; }
.connector-mark-sm { display: grid; place-items: center; width: 40px; height: 40px; border-radius: 11px; background: linear-gradient(135deg, #3b82f6, #06b6d4); color: #fff; font-size: 15px; font-weight: 700; flex-shrink: 0; }
.connector-info { min-width: 0; display: flex; flex-direction: column; gap: 4px; }
.connector-title-line { display: flex; align-items: center; gap: 8px; flex-wrap: wrap; }
.connector-title-line strong { color: #0f172a; font-size: 14px; font-weight: 600; }
.connector-sub { display: flex; align-items: center; gap: 10px; min-width: 0; }
.connector-id { font-family: var(--font-mono); font-size: 11px; color: #94a3b8; flex-shrink: 0; }
.connector-desc-sm { color: #64748b; font-size: 12px; min-width: 0; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.connector-acts { display: flex; align-items: center; gap: 6px; flex-shrink: 0; }
.connector-help { margin: 0 0 14px; color: #64748b; font-size: 12px; line-height: 1.6; }

/* ---------- 弹窗内列表 ---------- */
.assignment-list { max-height: 400px; overflow: auto; border-top: 1px solid #e8edf3; }
.assignment-item { padding: 10px 4px; border-bottom: 1px solid #e8edf3; }
.assign-name { display: inline-block; min-width: 150px; color: #172033; font-weight: 600; }
.assign-id { color: #94a3b8; font-size: 12px; }
.preset-list { max-height: 480px; overflow: auto; }
.preset-row { display: grid; grid-template-columns: 36px minmax(0,1fr) auto; align-items: center; gap: 12px; padding: 10px 4px; border-bottom: 1px solid #edf0f3; }
.preset-mark { display: grid; place-items: center; width: 36px; height: 36px; border: 1px solid #e1e7ee; border-radius: 10px; background: #fff; color: #20364d; font-size: 15px; font-weight: 700; flex-shrink: 0; }
.preset-info { min-width: 0; display: flex; flex-direction: column; gap: 2px; }
.preset-info strong { color: #102238; font-size: 14px; font-weight: 650; }
.preset-info span { color: #8795a5; font-size: 12px; }
</style>
