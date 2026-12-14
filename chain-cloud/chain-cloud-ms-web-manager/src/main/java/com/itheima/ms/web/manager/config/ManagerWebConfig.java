package com.itheima.ms.web.manager.config;

import com.itheima.chaincloud.common.interceptor.TokenInterceptor;
import com.itheima.chaincloud.common.interceptor.UserInterceptor;
import lombok.extern.slf4j.Slf4j;
import org.springframework.context.annotation.Configuration;
import org.springframework.web.servlet.config.annotation.CorsRegistry;
import org.springframework.web.servlet.config.annotation.InterceptorRegistry;
import org.springframework.web.servlet.config.annotation.WebMvcConfigurer;

import javax.annotation.Resource;

/**
 * 配置拦截器
 * 包含用户信息拦截器和token拦截器
 */
@Configuration
@Slf4j
public class ManagerWebConfig implements WebMvcConfigurer {

    //拦截的时候过滤掉swagger相关路径和登录相关接口
    // 注意：/login/** 不匹配单段路径 /login，必须同时列出两个才能稳妥覆盖
    private static final String[] EXCLUDE_PATH_PATTERNS = new String[]{
            "/swagger-ui.html",
            "/webjars/**",
            "/swagger-resources",
            "/v2/api-docs",
            "/login",          // 单段路径匹配 POST /login
            "/login/**",       // 多段路径匹配后续扩展
            "/captcha",
            "/workspace/**"};
    @Resource
    private UserInterceptor userInterceptor;
    @Resource
    private TokenInterceptor tokenInterceptor;

    @Override
    public void addInterceptors(InterceptorRegistry registry) {
        // 用户信息拦截器
        registry.addInterceptor(userInterceptor).excludePathPatterns(EXCLUDE_PATH_PATTERNS).addPathPatterns("/**");
        // token拦截器
        registry.addInterceptor(tokenInterceptor).excludePathPatterns(EXCLUDE_PATH_PATTERNS).addPathPatterns("/**");
    }

    @Override
    public void addCorsMappings(CorsRegistry registry) {
        registry.addMapping("/**") //对所有的请求有效
                .allowedOriginPatterns("*") //对所有的域名都放行
                .allowedHeaders("*") //放行所有的请求头信息
                .allowCredentials(true) //是否发送cookie
                .allowedMethods("*"); //放行所有的请求方法
    }
}